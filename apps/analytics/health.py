"""Вывод о здоровье сайта простыми словами (блок «Вывод» на странице «Скорость») и уведомления в Telegram.

verdict() — чистая функция: по счётчикам скорости за 15 минут и нагрузке сейчас говорит, всё ли в порядке, что не так,
почему и что делать. watch() раз в минуту (из любого запроса) проверяет и шлёт в Telegram тревогу, а вечером итог дня."""

from __future__ import annotations

import json
import logging
import threading
import time

from . import speed

log = logging.getLogger(__name__)

WINDOW_MIN = 15
SLOW_P95_MS = 1000          # 95% ответов дольше секунды — медленно
MIN_REQUESTS = 20           # редкие страницы не судим по паре запросов
CPU_BUSY = 0.85             # загрузка процессора (load average / ядра)
DB_LIMIT = 100              # предел подключений PostgreSQL
SITE_CEILING = 60           # потолок ограничителя (deploy/nginx/portal.conf): запросов в работе
ALERT_REPEAT = 30 * 60      # одну и ту же тревогу не чаще раза в полчаса
ALERT_SLOW_MS = 2000        # в Telegram «медленно» только если 95% дольше 2 с (на странице «Скорость» — от 1 с)
DAY_REPORT_HOUR = 20        # итог дня в 20:00 по Минску


def _sec(ms) -> str:
    return f"{ms / 1000:.1f}".replace(".", ",") + " с"


def verdict(stats: dict, load: dict) -> dict:
    """stats: {группа: speed.Stat} за 15 минут; load: inflight, cpu (0..1 или None), db (подключений или None).
    Ответ: {"level": ok|warn|bad, "items": [{level, title, text, advice, key}]}."""
    items = []
    cpu, db, inflight = load.get("cpu"), load.get("db"), load.get("inflight") or 0
    busy = []
    if cpu is not None and cpu >= CPU_BUSY:
        busy.append(f"процессор загружен на {cpu * 100:.0f}%")
    if inflight >= SITE_CEILING * 0.75:
        busy.append(f"{inflight} запросов одновременно при потолке {SITE_CEILING}")
    if db is not None and db >= DB_LIMIT * 0.8:
        busy.append(f"{db} подключений к базе из {DB_LIMIT}")
    for group, s in stats.items():
        if s.errors:
            items.append({
                "level": "bad", "key": f"err:{group}",
                "title": f"Ошибки: {s.errors} за {WINDOW_MIN} минут на странице «{speed.label_of(group)}»",
                "text": f"Из {s.n} открытий {s.errors} закончились ошибкой сервера (5xx).",
                "advice": ("Сервер перегружен: " + ", ".join(busy) + ". Если держится дольше 10 минут — добавить ядра "
                           "у хостера.") if busy else
                          "Нагрузка нормальная, значит ошибка в самой странице: перешлите это сообщение Claude, "
                          "адреса с ошибкой — в списке «Медленные и ошибки» на странице «Скорость».",
            })
    for group, s in stats.items():
        p95 = s.p95
        if s.n >= MIN_REQUESTS and p95 is not None and p95 > SLOW_P95_MS:
            cause = ", ".join(busy) if busy else "сервер не перегружен, страница тяжёлая сама по себе"
            items.append({
                "level": "bad" if p95 > 3 * SLOW_P95_MS else "warn", "key": f"slow:{group}",
                "alert": bool(busy) or p95 >= ALERT_SLOW_MS,
                "title": f"Медленно: «{speed.label_of(group)}», 95% за {_sec(p95)}",
                "text": f"Причина: {cause}. Открытий за {WINDOW_MIN} минут: {s.n}, обычно {_sec(s.p50 or 0)}.",
                "advice": "Если это наплыв зрителей и держится дольше 10 минут — добавить ядра у хостера."
                          if busy else "Перешлите это сообщение Claude: страницу нужно ускорить.",
            })
    if busy and not items:
        items.append({"level": "warn", "key": "busy", "title": "Сервер загружен: " + ", ".join(busy),
                      "text": "Страницы пока отвечают быстро и без ошибок.",
                      "advice": "Если держится дольше 10 минут, при следующем наплыве начнутся задержки: "
                                "стоит добавить ядра у хостера."})
    if not items:
        all_ = speed.total(stats)
        fast = f", 95% страниц быстрее {_sec(all_.p95)}" if all_.p95 is not None else ""
        items.append({"level": "ok", "key": "ok", "title": "Всё в порядке",
                      "text": f"{all_.n} открытий за {WINDOW_MIN} минут{fast}, ошибок нет.", "advice": ""})
    order = {"bad": 0, "warn": 1, "ok": 2}
    items.sort(key=lambda i: order[i["level"]])
    return {"level": items[0]["level"], "items": items}


def current(now: float | None = None) -> dict:
    """Вывод по живым данным: счётчики за 15 минут из Redis и нагрузка сейчас."""
    from .speed_views import _load_now

    now = now or speed.now()
    st = speed.store()
    minute = int(now // 60)
    stats = speed.merge(st.hashes_get([f"m:{m}" for m in range(minute - WINDOW_MIN + 1, minute + 1)]))
    load = _load_now(st, now)
    cpu = load["loadavg"][0] / load["cpus"] if load.get("loadavg") and load.get("cpus") else None
    return verdict(stats, {"cpu": cpu, "db": load.get("db"), "inflight": load.get("inflight")})


# ---------- Telegram ----------

def _token() -> str:
    from django.conf import settings

    return getattr(settings, "TELEGRAM_BOT_TOKEN", "") or ""


def _chat_id(token: str) -> str:
    """Номер чата: из настроек, иначе последний, кто написал боту (запоминается навсегда)."""
    from django.conf import settings
    from django.core.cache import cache

    chat = getattr(settings, "TELEGRAM_CHAT_ID", "") or cache.get("health:tg_chat") or ""
    if chat:
        return str(chat)
    data = _call(token, "getUpdates", {})
    for upd in reversed((data or {}).get("result", [])):
        msg = upd.get("message") or upd.get("my_chat_member") or {}
        chat = (msg.get("chat") or {}).get("id")
        if chat:
            cache.set("health:tg_chat", str(chat), None)
            return str(chat)
    return ""


def _call(token: str, method: str, payload: dict) -> dict | None:
    import urllib.request

    req = urllib.request.Request(f"https://api.telegram.org/bot{token}/{method}",
                                 data=json.dumps(payload).encode(), headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            return json.loads(resp.read())
    except Exception:  # noqa: BLE001  Telegram недоступен: сайт от этого не страдает
        log.warning("telegram: %s не отправлено", method, exc_info=True)
        return None


def send(text: str) -> bool:
    """Сообщение администратору. Без токена (TELEGRAM_BOT_TOKEN) ничего не делает."""
    token = _token()
    if not token:
        return False
    chat = _chat_id(token)
    if not chat:
        return False
    return bool(_call(token, "sendMessage", {"chat_id": chat, "text": text, "disable_web_page_preview": True}))


def alert_text(v: dict, site: str = "portal.bfla.eu") -> str:
    lines = ["🔴 Сайт: проблемы" if v["level"] == "bad" else "🟡 Сайт: внимание"]
    for i in v["items"]:
        if i["level"] == "ok":
            continue
        lines += ["", i["title"], i["text"]]
        if i["advice"]:
            lines.append("Что делать: " + i["advice"])
    if any("ядра" in i["advice"] for i in v["items"]):
        from . import hoster

        if hoster.enabled():
            lines += ["", hoster.advice(hoster.vm_info())]
    lines += ["", f"Подробно: https://{site}/analytics/speed/"]
    return "\n".join(lines)


def day_report(day_start: float, now: float) -> str:
    """Итог дня по часовым счётчикам: посетители (открытия страниц), пиковый час, самые медленные страницы, ошибки."""
    from django.core.cache import cache

    st = speed.store()
    hours = list(range(int(day_start // 3600), int(now // 3600) + 1))
    hashes = st.hashes_get([f"h:{h}" for h in hours])
    per_hour = [speed.total(speed.merge([h])) for h in hashes]
    stats = speed.merge(hashes)
    all_ = speed.total(stats)
    peak_i = max(range(len(per_hour)), key=lambda i: per_hour[i].n) if per_hour else None
    from .speed_views import _local

    peak = cache.get(f"health:peak:{int(day_start)}") or {}
    lines = ["📊 Итог дня на сайте", "", f"Открытий страниц: {all_.n}"]
    if peak_i is not None and per_hour[peak_i].n:
        lines.append(f"Самый загруженный час: {_local(hours[peak_i] * 3600, '%H:00')}, {per_hour[peak_i].n} открытий")
    if peak:
        lines.append(f"Пик нагрузки: процессор {peak.get('cpu', 0):.0f}%, одновременно запросов {peak.get('inflight', 0)}"
                     + (f", подключений к базе {peak['db']}" if peak.get("db") else ""))
    slow = sorted(((g, s) for g, s in stats.items() if s.n >= 50 and s.p95), key=lambda x: -x[1].p95)[:3]
    if slow:
        lines.append("Самые медленные страницы (95% быстрее):")
        lines += [f"  • {speed.label_of(g)}: {_sec(s.p95)}" for g, s in slow]
    lines.append(f"Ошибок сервера: {all_.errors}" if all_.errors else "Ошибок сервера не было ✅")
    return "\n".join(lines)


def watch(now: float | None = None, send_fn=None) -> None:
    """Раз в минуту на весь сайт: тревога в Telegram при ошибках и медленной работе, вечером итог дня."""
    from django.core.cache import cache
    from django.utils import timezone

    if not _token() and send_fn is None:
        return
    send_fn = send_fn or send
    now = now or speed.now()
    if not cache.add("health:watch", 1, 60):
        return
    v = current(now)
    _remember_peak(now)
    # В Telegram — только то, что стоит внимания: ошибки, перегрузка, страницы с 95% дольше 2 с.
    # Каждая тревога не чаще раза в 30 минут, и всё сообщение тоже не чаще раза в 30 минут,
    # кроме случая, когда появилась новая ошибка (🔴).
    items = [i for i in v["items"] if i["level"] != "ok" and i.get("alert", True)]
    if items:
        fresh = [i for i in items if cache.add(f"health:sent:{i['key']}", 1, ALERT_REPEAT)]
        urgent = any(i["key"].startswith("err:") for i in fresh)
        if fresh and (urgent or cache.add("health:sent:any", 1, ALERT_REPEAT)):
            level = "bad" if any(i["level"] == "bad" for i in items) else "warn"
            send_fn(alert_text({"level": level, "items": items}))
    local = timezone.localtime()
    if local.hour >= DAY_REPORT_HOUR and cache.add(f"health:day:{local.date()}", 1, 2 * 24 * 3600):
        start = local.replace(hour=0, minute=0, second=0, microsecond=0).timestamp()
        send_fn(day_report(start, now))


def _remember_peak(now: float) -> None:
    from django.core.cache import cache
    from django.utils import timezone

    from .speed_views import _load_now

    load = _load_now(speed.store(), now)
    cpu = load["loadavg"][0] / load["cpus"] * 100 if load.get("loadavg") and load.get("cpus") else 0
    local = timezone.localtime()
    key = f"health:peak:{int(local.replace(hour=0, minute=0, second=0, microsecond=0).timestamp())}"
    peak = cache.get(key) or {}
    peak = {"cpu": max(peak.get("cpu", 0), cpu), "inflight": max(peak.get("inflight", 0), load.get("inflight") or 0),
            "db": max(peak.get("db") or 0, load.get("db") or 0)}
    cache.set(key, peak, 2 * 24 * 3600)


_last_spawn = 0.0


def watch_soon() -> None:
    """Из middleware: проверка в отдельном потоке, ответ посетителю не ждёт ни Redis, ни Telegram.
    Поток не чаще раза в минуту на процесс, а сама проверка — раз в минуту на весь сайт (watch)."""
    global _last_spawn
    if not _token() or time.monotonic() - _last_spawn < 60:
        return
    _last_spawn = time.monotonic()
    threading.Thread(target=_watch_safe, daemon=True).start()


def _watch_safe():
    from django.db import connection

    try:
        watch()
    except Exception:  # noqa: BLE001
        log.warning("health: проверка не удалась", exc_info=True)
    finally:
        connection.close()
