"""Вывод о здоровье сайта и уведомления в Telegram (apps/analytics/health.py)."""

from apps.analytics import health, speed


def _stat(n, ms_each, errors=0):
    s = speed.Stat()
    for _ in range(n):
        s.n += 1
        s.ms += ms_each
        s.hist[speed.bucket_of(ms_each)] += 1
    s.errors = errors
    return s


def test_all_fine():
    v = health.verdict({"lynx:online": _stat(100, 120)}, {"cpu": 0.3, "db": 20, "inflight": 3})
    assert v["level"] == "ok" and v["items"][0]["title"] == "Всё в порядке" and "ошибок нет" in v["items"][0]["text"]


def test_slow_page_under_load_names_the_cause_and_what_to_do():
    v = health.verdict({"lynx:online_event+hx": _stat(200, 1400)}, {"cpu": 0.95, "db": 30, "inflight": 35})
    item = v["items"][0]
    assert v["level"] == "warn" and item["title"].startswith("Медленно: «Онлайн · вид · обновление», 95% за 1,")
    assert "процессор загружен на 95%" in item["text"] and "добавить ядра" in item["advice"]


def test_errors_without_load_point_to_the_page():
    v = health.verdict({"athletes:detail": _stat(50, 100, errors=12)}, {"cpu": 0.2, "db": 10, "inflight": 1})
    assert v["level"] == "bad" and v["items"][0]["title"] == "Ошибки: 12 за 15 минут на странице «Карточка спортсмена»"
    assert "ошибка в самой странице" in v["items"][0]["advice"]


def test_watch_sends_alert_once_per_half_hour(db, settings, monkeypatch):
    settings.TELEGRAM_BOT_TOKEN = "x"
    sent = []
    bad = {"level": "bad", "items": [{"level": "bad", "key": "err:x", "title": "Ошибки", "text": "t", "advice": "a"}]}
    monkeypatch.setattr(health, "current", lambda now=None: bad)
    monkeypatch.setattr(health, "_remember_peak", lambda now: None)
    from django.core.cache import cache

    health.watch(now=1000.0, send_fn=sent.append)
    cache.delete("health:watch")
    health.watch(now=1100.0, send_fn=sent.append)
    alerts = [m for m in sent if m.startswith("🔴")]
    assert len(alerts) == 1 and "Что делать: a" in alerts[0]


def test_speed_page_shows_verdict(admin_client, monkeypatch):
    import os

    monkeypatch.setattr(os, "getloadavg", lambda: (0.1, 0.1, 0.1))    # загрузка машины, где идут тесты, не в счёт
    page = admin_client.get("/analytics/speed/").content.decode()
    assert "Вывод" in page and "Всё в порядке" in page


def test_telegram_stays_quiet_on_mild_slowness_and_new_pages_dont_resend(db, settings, monkeypatch):
    """1,1 с при неперегруженном сервере — только на странице «Скорость»; новые медленные страницы
    не шлют сообщение каждую минуту, а новая ошибка шлёт сразу."""
    from django.core.cache import cache
    settings.TELEGRAM_BOT_TOKEN = "x"
    monkeypatch.setattr(health, "_remember_peak", lambda now: None)
    from django.utils import timezone

    for k in ("health:watch", "health:sent:any"):
        cache.delete(k)
    cache.set(f"health:day:{timezone.localtime().date()}", 1)   # после 20:00 по Минску иначе придёт «Итог дня»
    sent = []

    def item(key, level="warn", alert=True):
        return {"level": level, "key": key, "title": key, "text": "t", "advice": "", "alert": alert}

    def run(*items):
        cache.delete("health:watch")
        monkeypatch.setattr(health, "current", lambda now=None: {"level": "warn", "items": list(items)})
        health.watch(now=1000.0, send_fn=sent.append)

    run(item("slow:a", alert=False))
    assert sent == []                                   # мягко медленно: в Telegram не шлём
    run(item("slow:b"))
    run(item("slow:b"), item("slow:c"))                 # новая страница через минуту: не шлём
    assert len(sent) == 1
    run(item("slow:c"), item("err:x", level="bad"))     # новая ошибка: шлём сразу
    assert len(sent) == 2 and sent[-1].startswith("🔴")
