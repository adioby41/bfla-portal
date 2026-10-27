"""Telegram-бот приложения «Жизнь».

Включается, если в .env есть LIFE_TG_TOKEN (токен от @BotFather).
- Привязка: написать боту «/start <пароль от сайта>». Бот отвечает только этому чату.
- Каждый вечер в LIFE_TG_TIME (по умолчанию 21:30 по Минску) присылает карточку дня:
  полезные привычки, срывы и оценка дня кнопками. Нажатия сразу пишутся в базу,
  сайт подтягивает их сам.
- По воскресеньям вместе с карточкой присылает ИИ-разбор недели, если задан ключ ИИ.
- Команды: /day карточка дня, /good текст, /bad текст, /week разбор недели, /help.
"""
import json
import os
import threading
import time
import urllib.parse
import urllib.request

import ai
import store

TOKEN = os.environ.get("LIFE_TG_TOKEN", "")
PASSWORD = os.environ.get("LIFE_PASSWORD", "")
REMIND_AT = os.environ.get("LIFE_TG_TIME", "21:30")
SITE_URL = os.environ.get("LIFE_URL", "https://life.dziamidzik.online")
TG_FILE = os.path.join(store.DATA_DIR, "tg.json")
API = f"https://api.telegram.org/bot{TOKEN}/"
DOW = ["понедельник", "вторник", "среда", "четверг", "пятница", "суббота", "воскресенье"]
MONTHS = ["января", "февраля", "марта", "апреля", "мая", "июня", "июля", "августа", "сентября", "октября", "ноября", "декабря"]
SCORE_WORDS = ["", "Ужасно", "Очень плохо", "Плохо", "Так себе", "Средне", "Нормально", "Хорошо", "Очень хорошо", "Отлично", "Лучший день"]


def call(method, **params):
    data = json.dumps(params).encode()
    req = urllib.request.Request(API + method, data=data, headers={"content-type": "application/json"})
    with urllib.request.urlopen(req, timeout=70) as r:
        return json.loads(r.read())


def safe(method, **params):
    try:
        return call(method, **params)
    except Exception as e:
        print(f"tg {method} error: {e}", flush=True)
        return None


def cfg():
    try:
        with open(TG_FILE, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def save_cfg(c):
    os.makedirs(store.DATA_DIR, exist_ok=True)
    with open(TG_FILE, "w", encoding="utf-8") as f:
        json.dump(c, f)


def human_date(iso):
    y, m, d = map(int, iso.split("-"))
    import datetime
    wd = datetime.date(y, m, d).weekday()
    return f"{DOW[wd].capitalize()}, {d} {MONTHS[m - 1]}"


def card(d):
    """Текст и кнопки карточки дня."""
    st = store.read_state()
    habits = st.get("habits", [])
    good = [h for h in habits if h.get("type") == "good"]
    bad = [h for h in habits if h.get("type") == "bad"]
    entry = (st.get("log") or {}).get(d) or {"h": {}}
    hs = entry.get("h", {})
    score = store.day_score(entry)
    n = sum(1 for h in good if hs.get(h["id"]))
    lines = [f"<b>{human_date(d)}</b>"]
    if good:
        lines.append(f"Привычки: {n} из {len(good)}")
    lines.append(f"Оценка дня: {score} из 10, {SCORE_WORDS[score].lower()}" if score else "Оценка дня: не стоит")
    slips = [h["name"] for h in bad if hs.get(h["id"])]
    if slips:
        lines.append("Срывы: " + ", ".join(slips))
    if not habits:
        lines.append("\nПривычки ещё не выбраны. Выбери их на сайте.")
    else:
        lines.append("\nОтметь, что сделал. Вредные нажимай, только если был срыв.")
    lines.append("Написать про день: /good что было хорошо, /bad что было плохо")
    kb = []
    row = []
    for h in good:
        row.append({"text": ("✓ " if hs.get(h["id"]) else "○ ") + h["name"], "callback_data": f"h:{d}:{h['id']}"})
        if len(row) == 2:
            kb.append(row)
            row = []
    if row:
        kb.append(row)
    if bad:
        kb.append([{"text": "· срывы ·", "callback_data": "noop"}])
        row = []
        for h in bad:
            row.append({"text": ("✕ " if hs.get(h["id"]) else "○ ") + h["name"], "callback_data": f"h:{d}:{h['id']}"})
            if len(row) == 2:
                kb.append(row)
                row = []
        if row:
            kb.append(row)
    kb.append([{"text": "· оценка дня ·", "callback_data": "noop"}])
    for chunk in (range(1, 6), range(6, 11)):
        kb.append([{"text": f"[{i}]" if i == score else str(i), "callback_data": f"s:{d}:{i}"} for i in chunk])
    kb.append([{"text": "Открыть «Жизнь»", "url": SITE_URL}])
    return "\n".join(lines), {"inline_keyboard": kb}


def send_card(chat, d=None):
    text, kb = card(d or store.today())
    safe("sendMessage", chat_id=chat, text=text, parse_mode="HTML", reply_markup=kb)


def send_review(chat):
    try:
        text = ai.review(store.read_state())
    except ai.AIError as e:
        safe("sendMessage", chat_id=chat, text=str(e))
        return
    wk = store.add_days(store.today(), -6)
    store.update_state(lambda s: s.__setitem__("ai", {"text": text, "at": store.now().isoformat(timespec="minutes"), "from": wk}))
    safe("sendMessage", chat_id=chat, text="Разбор недели\n\n" + text)


def handle_callback(q, chat):
    data = q.get("data", "")
    if data == "noop":
        return safe("answerCallbackQuery", callback_query_id=q["id"])
    kind, d, val = (data.split(":", 2) + ["", "", ""])[:3]

    def apply(s):
        e = store.day_log(s, d)
        if kind == "h":
            e["h"][val] = not e["h"].get(val)
            return "Отмечено" if e["h"][val] else "Снято"
        if kind == "s":
            n = int(val)
            e["score"] = 0 if store.day_score(e) == n else n
            e["mood"] = ""
            return f"Оценка {n}" if e["score"] else "Оценка снята"

    note = store.update_state(apply) if kind in ("h", "s") else None
    safe("answerCallbackQuery", callback_query_id=q["id"], text=note or "")
    text, kb = card(d)
    safe("editMessageText", chat_id=chat, message_id=q["message"]["message_id"], text=text, parse_mode="HTML", reply_markup=kb)


def handle_message(m, c):
    chat = m["chat"]["id"]
    text = (m.get("text") or "").strip()
    bound = c.get("chat")
    if text.startswith("/start"):
        given = text[6:].strip()
        if bound == chat:
            return safe("sendMessage", chat_id=chat, text="Я уже привязан к тебе. /day покажет карточку дня, /help остальные команды.")
        if not bound and PASSWORD and given == PASSWORD:
            c["chat"] = chat
            save_cfg(c)
            safe("sendMessage", chat_id=chat, text=f"Готово, привязал. Каждый вечер в {REMIND_AT} пришлю карточку дня.\n/help список команд.")
            return send_card(chat)
        return safe("sendMessage", chat_id=chat, text="Чтобы привязать бота, отправь: /start пароль от сайта «Жизнь».")
    if chat != bound:
        return
    d = store.today()
    if text.startswith("/day") or text.startswith("/today"):
        return send_card(chat)
    if text.startswith("/good") or text.startswith("/bad"):
        field = "note" if text.startswith("/good") else "bad"
        body = text.split(" ", 1)[1].strip() if " " in text else ""
        if not body:
            return safe("sendMessage", chat_id=chat, text="Напиши текст после команды, например: /good пробежал 10 км")

        def apply(s):
            e = store.day_log(s, d)
            e[field] = (e.get(field, "").rstrip() + "\n" + body).strip()
        store.update_state(apply)
        return safe("sendMessage", chat_id=chat, text="Записал в «что было хорошо»." if field == "note" else "Записал в «что было плохо».")
    if text.startswith("/week"):
        safe("sendMessage", chat_id=chat, text="Собираю разбор недели, это займёт до минуты.")
        return send_review(chat)
    return safe("sendMessage", chat_id=chat, text=(
        "Команды:\n/day карточка дня с кнопками\n/good текст: что было хорошо\n/bad текст: что было плохо\n/week разбор недели от ИИ\n\n"
        f"Карточку дня присылаю сам каждый вечер в {REMIND_AT}."))


def reminder_due(c):
    t = store.now()
    hh, mm = map(int, REMIND_AT.split(":"))
    return c.get("chat") and c.get("last") != t.date().isoformat() and (t.hour, t.minute) >= (hh, mm)


def loop():
    offset = None
    while True:
        try:
            c = cfg()
            if reminder_due(c):
                c["last"] = store.today()
                save_cfg(c)
                send_card(c["chat"])
                if store.now().weekday() == 6 and ai.provider():
                    send_review(c["chat"])
            params = {"timeout": 25, "allowed_updates": ["message", "callback_query"]}
            if offset:
                params["offset"] = offset
            res = call("getUpdates", **params)
            for u in res.get("result", []):
                offset = u["update_id"] + 1
                c = cfg()
                if "callback_query" in u:
                    q = u["callback_query"]
                    if q.get("message", {}).get("chat", {}).get("id") == c.get("chat"):
                        handle_callback(q, c["chat"])
                elif "message" in u:
                    handle_message(u["message"], c)
        except Exception as e:
            print(f"tg loop error: {e}", flush=True)
            time.sleep(10)


def start():
    if not TOKEN:
        print("telegram: LIFE_TG_TOKEN не задан, бот выключен", flush=True)
        return
    safe("setMyCommands", commands=[
        {"command": "day", "description": "Карточка дня"},
        {"command": "good", "description": "Что было хорошо"},
        {"command": "bad", "description": "Что было плохо"},
        {"command": "week", "description": "Разбор недели от ИИ"},
        {"command": "help", "description": "Команды"},
    ])
    threading.Thread(target=loop, daemon=True).start()
    print(f"telegram: бот запущен, напоминание в {REMIND_AT}", flush=True)
