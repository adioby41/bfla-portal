"""Кнопки бота уведомлений в Telegram: ручная проверка сайта.

Telegram присылает нажатия на /tg/hook/ (вебхук, его ставит `manage.py telegram_setup` при выкладке).
Отвечаем только чату администратора (тот же, куда идут тревоги). Внизу чата постоянно висят три кнопки:
«Сейчас» — вывод за 15 минут и нагрузка; «Итог дня» — итог с полуночи; «Проверить страницы» — разовая проверка
основных страниц, как кнопка на странице «Скорость»; «Сервер» — ядра, память и расход у hoster.by.
/reboot перезагружает сервер через hoster API, только после ответа кодом подтверждения."""

from __future__ import annotations

import hashlib
import hmac
import json
import logging
import secrets
import threading

from django.conf import settings
from django.core.cache import cache
from django.http import HttpResponse, HttpResponseForbidden
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from . import health, hoster, speed

log = logging.getLogger(__name__)

BTN_NOW = "📊 Сейчас"
BTN_DAY = "📅 Итог дня"
BTN_CHECK = "🔎 Проверить страницы"
BTN_SERVER = "🖥 Сервер"
KEYBOARD = {"keyboard": [[{"text": BTN_NOW}, {"text": BTN_DAY}], [{"text": BTN_CHECK}, {"text": BTN_SERVER}]],
            "resize_keyboard": True, "is_persistent": True}
COMMANDS = [("now", "Как сайт работает сейчас"), ("day", "Итог дня"), ("check", "Проверить основные страницы"),
            ("server", "Ядра, память и расход сервера"), ("reboot", "Перезагрузить сервер (с подтверждением)")]
CHAT_KEY = "health:tg_chat"
KEYBOARD_KEY = "health:tg_keyboard:2"   # новая клавиатура (кнопка «Сервер»): отправить один раз заново
REBOOT_KEY = "hoster:reboot_code"
REBOOT_TTL = 120                        # код подтверждения перезагрузки живёт 2 минуты
CHECK_OK_MS = 700       # «Проверить страницы»: до 0,7 с нормально
CHECK_SLOW_MS = 2000    # от 2 с медленно (пока страницы нет в кеше, первое открытие дольше обычного)


def secret(token: str) -> str:
    """Пароль вебхука: Telegram шлёт его в заголовке, по нему отличаем настоящие нажатия от чужих запросов."""
    return hashlib.sha256(f"bfla-webhook:{token}".encode()).hexdigest()[:48]


def claim_code(token: str) -> str:
    """Код, которым администратор привязывает свой чат: «/owner КОД». Виден только на сервере
    (manage.py telegram_setup печатает его, когда чат не задан), из токена не угадывается."""
    return hashlib.sha256(f"bfla-claim:{token}".encode()).hexdigest()[:10]


def _claim(chat: str) -> None:
    cache.set(CHAT_KEY, chat, None)
    health._call(health._token(), "sendMessage", {
        "chat_id": chat, "reply_markup": KEYBOARD,
        "text": f"Готово, бот отвечает этому чату.\nЧтобы чат не терялся после очистки Redis, добавьте на сервере "
                f"в /opt/bfla-portal/.env строку TELEGRAM_CHAT_ID={chat}"})


def owner_chat() -> str:
    return str(getattr(settings, "TELEGRAM_CHAT_ID", "") or cache.get(CHAT_KEY) or "")


def _pct(x) -> str:
    return f"{x:.0f}%"


def now_text(now: float | None = None) -> str:
    """Кнопка «Сейчас»: тот же вывод, что на странице «Скорость», и нагрузка в эту минуту."""
    from .speed_views import _load_now

    now = now or speed.now()
    v = health.current(now)
    load = _load_now(speed.store(), now)
    head = {"ok": "✅ Сайт работает нормально", "warn": "🟡 Сайт: внимание", "bad": "🔴 Сайт: проблемы"}[v["level"]]
    lines = [head, ""]
    for i in v["items"]:
        lines += [i["title"], i["text"]]
        if i["advice"]:
            lines.append("Что делать: " + i["advice"])
        lines.append("")
    lines.append("Нагрузка сейчас:")
    if load.get("loadavg") and load.get("cpus"):
        lines.append(f"  • процессор {_pct(min(load['loadavg'][0] / load['cpus'], 1) * 100)}")
    lines.append(f"  • запросов в работе {load['inflight']} из {health.SITE_CEILING}")
    lines.append(f"  • открытий в секунду {load['rps_5']:.1f}".replace(".", ","))
    if load.get("db") is not None:
        lines.append(f"  • подключений к базе {load['db']} из {health.DB_LIMIT}")
    lines += ["", f"Подробно: https://{_host()}/analytics/speed/"]
    return "\n".join(lines)


def day_text(now: float | None = None) -> str:
    now = now or speed.now()
    local = timezone.localtime(timezone.datetime.fromtimestamp(now, tz=timezone.get_current_timezone()))
    start = local.replace(hour=0, minute=0, second=0, microsecond=0).timestamp()
    return health.day_report(start, now).replace("📊 Итог дня на сайте", f"📅 Итог дня на {local:%H:%M}", 1)


def check_text() -> str:
    from .speed_views import PROBE_KEY, run_probe

    probe = run_probe(_host(), secure=True)
    note = ""
    if probe is None:
        probe = cache.get(PROBE_KEY) or {"at": "", "rows": []}
        note = "Проверка уже была меньше минуты назад, показываю её.\n"
    def mark(ms):                      # одно открытие, не среднее: пороги мягче, чем у таблицы «Скорость»
        return "✅" if ms < CHECK_OK_MS else ("🟡" if ms < CHECK_SLOW_MS else "🔴")

    lines = [f"🔎 Проверка страниц {probe['at']}", note.rstrip()] if note else [f"🔎 Проверка страниц {probe['at']}"]
    bad = 0
    for r in probe["rows"]:
        failed = r["status"] != 200
        bad += failed or r["ms"] >= CHECK_SLOW_MS
        status = "" if r["status"] == 200 else f", ответ {r['status']}"
        sec = f"{r['ms'] / 1000:.2f}".replace(".", ",")
        lines.append(f"{'🔴' if failed else mark(r['ms'])} {r['label']}: {sec} с{status}")
    lines += ["", "✅ до 0,7 с · 🟡 до 2 с · 🔴 дольше или ошибка",
              "Все страницы открываются нормально." if not bad else
              "Есть медленные (от 2 с) или с ошибкой: перешлите это сообщение Claude."]
    return "\n".join(lines)


def server_text() -> str:
    if not hoster.enabled():
        return "Ключи hoster API не заданы (секреты HOSTER_ACCESS_KEY и HOSTER_SECRET_KEY)."
    info = hoster.vm_info(cached=False)
    if not info:
        return "Хостер сейчас не ответил. Попробуйте через минуту или посмотрите в кабинете hoster.by."
    cpu, ram = hoster.recommend(info)
    return "\n".join([
        "🖥 " + hoster.summary(info), "",
        f"Если не хватает (наплыв, Чемпионат РБ): {cpu} ядер / {ram} ГБ. Ядра и память меняются только "
        f"в кабинете hoster.by: напишите Claude «поставь {cpu}/{ram}», он сделает после вашего «да».",
        "Сайт завис и не отвечает: /reboot перезагрузит сервер (спрошу подтверждение)."])


def reboot_ask() -> str:
    if not hoster.enabled():
        return "Ключи hoster API не заданы, перезагрузить отсюда нельзя."
    code = f"{secrets.randbelow(9000) + 1000}"
    cache.set(REBOOT_KEY, code, REBOOT_TTL)
    return (f"⚠️ Перезагрузить сервер портала? Сайт, онлайн-результаты и приём Lynx будут недоступны 2–5 минут.\n"
            f"Во время соревнований лучше в перерыве.\n\n"
            f"Чтобы подтвердить, отправьте код {code} в течение 2 минут. Любое другое сообщение отменяет.")


def reboot_confirm(text: str) -> str | None:
    """Ответ на код перезагрузки. None — ожидаемого кода нет, сообщение обычное."""
    code = cache.get(REBOOT_KEY)
    if not code:
        return None
    cache.delete(REBOOT_KEY)                      # код одноразовый: и верный, и неверный ответ его гасит
    if text != code:
        if text.isdigit() and len(text) == 4:
            return "Код не тот, перезагрузку отменил. Нужна — отправьте /reboot ещё раз."
        return None
    info = hoster.vm_info(cached=False)
    if not info:
        return "Хостер не ответил, сервер не перезагружен. Можно перезагрузить в кабинете hoster.by."
    log.warning("hoster: перезагрузка сервера %s по команде из Telegram", info["id"])
    try:
        hoster.reboot(info)
    except hoster.HosterError as e:
        return f"Хостер отказал: {e}. Сервер не перезагружен."
    return "🔄 Сервер перезагружается. Через 3–5 минут нажмите «📊 Сейчас», чтобы проверить, что сайт поднялся."


def help_text() -> str:
    return ("Кнопки внизу:\n"
            f"{BTN_NOW} — работает ли сайт нормально и какая нагрузка\n"
            f"{BTN_DAY} — сколько открытий, пик и ошибки с полуночи\n"
            f"{BTN_CHECK} — открыть основные страницы и замерить время\n"
            f"{BTN_SERVER} — ядра, память и расход сервера у hoster.by\n\n"
            "Тревоги приходят сами, когда что-то не так.")


ANSWERS = {BTN_NOW: now_text, "/now": now_text, "/status": now_text,
           BTN_DAY: day_text, "/day": day_text, "/today": day_text,
           BTN_CHECK: check_text, "/check": check_text,
           BTN_SERVER: server_text, "/server": server_text, "/reboot": reboot_ask}


def reply_for(text: str) -> str:
    cmd = (text or "").strip().split("@")[0]
    if cmd != "/reboot":
        confirmed = reboot_confirm(cmd)
        if confirmed is not None:
            return confirmed
    fn = ANSWERS.get(cmd)
    if fn is None:
        return help_text()
    try:
        return fn()
    except Exception:  # noqa: BLE001
        log.warning("telegram: ответ на %s не собрали", cmd, exc_info=True)
        return "Не получилось собрать ответ. Откройте страницу «Скорость»: " \
               f"https://{_host()}/analytics/speed/"


def _host() -> str:
    return getattr(settings, "SITE_HOST", "") or "portal.bfla.eu"


def _answer(chat: str, text: str) -> None:
    from django.db import connection

    try:
        health._call(health._token(), "sendMessage", {"chat_id": chat, "text": reply_for(text),
                                                       "disable_web_page_preview": True, "reply_markup": KEYBOARD})
    finally:
        connection.close()             # поток свой: подключение к базе возвращаем


def run_later(fn, *args) -> None:
    """Отвечаем в отдельном потоке: Telegram сразу получает «принято», а проверка страниц может идти секунды."""
    threading.Thread(target=fn, args=args, daemon=True).start()


@csrf_exempt
@require_POST
def webhook(request):
    token = health._token()
    got = request.headers.get("X-Telegram-Bot-Api-Secret-Token", "")
    if not token or not hmac.compare_digest(got, secret(token)):
        return HttpResponseForbidden()
    try:
        update = json.loads(request.body)
    except ValueError:
        return HttpResponse()
    msg = update.get("message") or {}
    chat = str((msg.get("chat") or {}).get("id") or "")
    if not chat or msg.get("chat", {}).get("type") != "private":
        return HttpResponse()
    owner = owner_chat()
    # Чат администратора не захватывается первым написавшим: бот умеет перезагружать сервер.
    # Чат задаётся TELEGRAM_CHAT_ID в .env или при выкладке (telegram_setup через getUpdates).
    text = (msg.get("text") or "").strip()
    token = health._token()
    if text.startswith("/owner ") and token and hmac.compare_digest(text[7:].strip(), claim_code(token)):
        run_later(_claim, chat)                    # код знает только тот, кто видит вывод на сервере
        return HttpResponse()
    if owner and chat == owner:
        run_later(_answer, chat, msg.get("text", ""))
    return HttpResponse()


def setup(site_host: str | None = None) -> dict:
    """Поставить вебхук и меню команд. Вызывается при выкладке; повторный вызов ничего не ломает."""
    token = health._token()
    if not token:
        return {"ok": False, "why": "нет токена"}
    owner = health._chat_id(token)     # пока вебхука нет, getUpdates ещё может подсказать чат
    host = site_host or _host()
    hook = health._call(token, "setWebhook", {"url": f"https://{host}/tg/hook/", "secret_token": secret(token),
                                              "allowed_updates": ["message"], "drop_pending_updates": False})
    cmds = health._call(token, "setMyCommands",
                        {"commands": [{"command": c, "description": d} for c, d in COMMANDS]})
    keyboard = False
    if owner and not cache.get(KEYBOARD_KEY):
        keyboard = bool(health._call(token, "sendMessage", {"chat_id": owner, "text": help_text(),
                                                            "reply_markup": KEYBOARD}))
        cache.set(KEYBOARD_KEY, 1, None)
    res = {"ok": bool(hook and hook.get("ok")), "commands": bool(cmds and cmds.get("ok")),
           "chat": bool(owner), "keyboard_sent": keyboard}
    if not owner:
        res["how"] = f"чат не задан: напишите боту /owner {claim_code(token)}"
    return res
