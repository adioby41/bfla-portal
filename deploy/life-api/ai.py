"""ИИ-разбор недели для приложения «Жизнь».

Сервер сам собирает сводку за последние 7 дней (привычки, настроение, записи
«что было хорошо / плохо», спорт, чтение, задачи, цели) и отправляет её в модель.
Провайдер выбирается по ключу в .env:
  LIFE_GEMINI_KEY (или GEMINI_API_KEY)      — Google Gemini
  LIFE_ANTHROPIC_KEY (или ANTHROPIC_API_KEY) — Claude
Модель можно поменять через LIFE_AI_MODEL.
"""
import json
import os
import urllib.error
import urllib.request

from store import add_days, day_score, today

GEMINI_KEY = os.environ.get("LIFE_GEMINI_KEY") or os.environ.get("GEMINI_API_KEY") or ""
ANTHROPIC_KEY = os.environ.get("LIFE_ANTHROPIC_KEY") or os.environ.get("ANTHROPIC_API_KEY") or ""
MODEL = os.environ.get("LIFE_AI_MODEL", "")


class AIError(Exception):
    pass


def provider():
    if GEMINI_KEY:
        return "gemini"
    if ANTHROPIC_KEY:
        return "anthropic"
    return None


def _week(d_end):
    return [add_days(d_end, i - 6) for i in range(7)]


def summary(state, d_end=None):
    """Сводка недели простым текстом: её же видно в приложении под кнопкой разбора."""
    d_end = d_end or today()
    days = _week(d_end)
    prev = _week(add_days(d_end, -7))
    log = state.get("log", {})
    habits = state.get("habits", [])
    good = [h for h in habits if h.get("type") == "good"]
    bad = [h for h in habits if h.get("type") == "bad"]
    lines = [f"Неделя {days[0]} — {days[-1]}."]

    def done(d, hid):
        return bool((log.get(d) or {}).get("h", {}).get(hid))

    if good:
        lines.append("Полезные привычки (выполнено дней из 7, в скобках прошлая неделя):")
        for h in good:
            per = h.get("per")
            target = f", цель {per} раз в неделю" if per else ""
            lines.append(f"- {h['name']}: {sum(done(d, h['id']) for d in days)} ({sum(done(d, h['id']) for d in prev)}){target}")
    if bad:
        lines.append("Вредные привычки (дней со срывом из 7, в скобках прошлая неделя):")
        for h in bad:
            lines.append(f"- {h['name']}: {sum(done(d, h['id']) for d in days)} ({sum(done(d, h['id']) for d in prev)})")

    scores = [(d, day_score(log.get(d))) for d in days]
    sc = [s for _, s in scores if s]
    psc = [day_score(log.get(d)) for d in prev if day_score(log.get(d))]
    if sc:
        lines.append("Оценка дня 1-10 по дням: " + ", ".join(f"{d[5:]}: {s or '—'}" for d, s in scores))
        lines.append(f"Среднее {sum(sc) / len(sc):.1f}" + (f", прошлая неделя {sum(psc) / len(psc):.1f}" if psc else ""))
    notes_good = [f"{d[5:]}: {(log.get(d) or {}).get('note', '').strip()}" for d in days if (log.get(d) or {}).get("note", "").strip()]
    notes_bad = [f"{d[5:]}: {(log.get(d) or {}).get('bad', '').strip()}" for d in days if (log.get(d) or {}).get("bad", "").strip()]
    if notes_good:
        lines.append("Что было хорошо:\n" + "\n".join("- " + n[:300] for n in notes_good))
    if notes_bad:
        lines.append("Что было плохо:\n" + "\n".join("- " + n[:300] for n in notes_bad))

    wk = [w for w in state.get("workouts", []) if days[0] <= w.get("date", "") <= days[-1]]
    if wk:
        lines.append("Тренировки: " + "; ".join(f"{w['date'][5:]} {w.get('type')} {w.get('min', 0)} мин" + (f" {w.get('km')} км" if w.get("km") else "") for w in sorted(wk, key=lambda x: x["date"])))
    else:
        lines.append("Тренировок не было.")
    pages = sum(int((log.get(d) or {}).get("pages") or 0) for d in days)
    lines.append(f"Прочитано страниц: {pages}.")
    try:
        import cal
        evs = cal.events(days[0], days[-1]) if cal.get_url() else None
        if evs:
            lines.append(f"Встреч в календаре за неделю: {len(evs)}.")
    except Exception:
        pass
    rit = [d for d in days if (log.get(d) or {}).get("rit")]
    if state.get("rituals"):
        lines.append(f"Ритуалы пройдены в {len(rit)} днях из 7.")
    closed = [t["title"] for t in state.get("tasks", []) if t.get("done") and days[0] <= (t.get("doneOn") or "") <= days[-1]]
    if closed:
        lines.append("Закрытые задачи: " + "; ".join(closed[:15]))
    opened = [t for t in state.get("tasks", []) if not t.get("done") and t.get("when") in ("today", "week")]
    if opened:
        lines.append("Задачи в фокусе, не сделаны: " + "; ".join(t["title"] + (f" (срок {t['due']})" if t.get("due") else "") for t in opened[:15]))
    goals = [g for g in state.get("goals", []) if not g.get("done")]
    if goals:
        parts = []
        for g in goals[:20]:
            ts = [t for t in state.get("tasks", []) if t.get("goal") == g["id"]]
            p = f"{round(100 * sum(1 for t in ts if t.get('done')) / len(ts))}%" if ts else "без шагов"
            parts.append(f"{g['title']} ({'глобальная' if g.get('scope') == 'global' else 'текущая'}, {p})")
        lines.append("Цели: " + "; ".join(parts))
    j = state.get("journey") or {}
    if j.get("id"):
        lines.append(f"Мини-курс {j['id']}: пройдено дней {len(j.get('done', {}))} из 7.")
    return "\n".join(lines)


PROMPT = """Ты личный коуч Дмитрия: он вице-председатель Белорусской федерации лёгкой атлетики, следит за привычками, спортом, чтением и целями в своём приложении «Жизнь».
Ниже сводка его недели. Сделай короткий разбор на русском.

Структура:
1. Одна-две фразы, как прошла неделя в целом.
2. Что получилось: 2-3 пункта с цифрами из сводки.
3. Что проседает и почему, если по данным это видно: 2-3 пункта. Свяжи между собой привычки, срывы, спорт и настроение.
4. Три конкретных шага на следующую неделю. Маленькие и проверяемые.

Как писать: как сообщение другу, просто и по делу. Без эмодзи, без длинных тире, без канцелярских связок вроде «таким образом», «более того». Не противопоставляй через «не ..., а ...». Не повторяй мысль разными словами. Не выдумывай того, чего нет в сводке. Если данных мало, так и скажи и предложи, что начать отмечать. Не больше 200 слов.

Сводка:
"""


def _post(url, body, headers):
    req = urllib.request.Request(url, data=json.dumps(body).encode(), headers={"content-type": "application/json", **headers})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as e:
        detail = e.read().decode("utf-8", "replace")[:300]
        raise AIError(f"Сервис ИИ ответил ошибкой {e.code}: {detail}")
    except Exception as e:  # сеть, таймаут
        raise AIError(f"Не удалось связаться с сервисом ИИ: {e}")


def review(state):
    text = PROMPT + summary(state)
    p = provider()
    if p == "gemini":
        model = MODEL or "gemini-2.5-flash"
        j = _post(f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
                  {"contents": [{"parts": [{"text": text}]}], "generationConfig": {"temperature": 0.6}},
                  {"x-goog-api-key": GEMINI_KEY})
        try:
            return "".join(part.get("text", "") for part in j["candidates"][0]["content"]["parts"]).strip()
        except Exception:
            raise AIError("Gemini вернул пустой ответ")
    if p == "anthropic":
        model = MODEL or "claude-sonnet-5-5"
        j = _post("https://api.anthropic.com/v1/messages",
                  {"model": model, "max_tokens": 900, "messages": [{"role": "user", "content": text}]},
                  {"x-api-key": ANTHROPIC_KEY, "anthropic-version": "2023-06-01"})
        try:
            return "".join(b.get("text", "") for b in j["content"] if b.get("type") == "text").strip()
        except Exception:
            raise AIError("Claude вернул пустой ответ")
    raise AIError("Ключ ИИ не задан. Добавь LIFE_GEMINI_KEY или LIFE_ANTHROPIC_KEY в .env на сервере")
