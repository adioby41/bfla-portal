"""Кнопки Telegram-бота: только администратору, по паролю вебхука, ответы понятные."""
import json

import pytest

from apps.analytics import health, telegram_bot


@pytest.fixture
def bot(settings, monkeypatch):
    settings.TELEGRAM_BOT_TOKEN = "123:abc"
    settings.TELEGRAM_CHAT_ID = ""
    settings.SITE_HOST = "testserver"
    sent = []
    monkeypatch.setattr(health, "_call", lambda token, method, payload: sent.append((method, payload)) or {"ok": True})
    monkeypatch.setattr(telegram_bot, "run_later", lambda fn, *a: fn(*a))
    monkeypatch.setattr(health, "watch_soon", lambda: None)     # фоновая тревога не мешает считать отправленное
    from django.core.cache import cache
    cache.delete(telegram_bot.CHAT_KEY)
    return sent


def _post(client, text, chat=555, secret=None):
    body = {"update_id": 1, "message": {"chat": {"id": chat, "type": "private"}, "text": text}}
    return client.post("/tg/hook/", json.dumps(body), content_type="application/json",
                       HTTP_X_TELEGRAM_BOT_API_SECRET_TOKEN=secret or telegram_bot.secret("123:abc"))


def test_wrong_secret_is_refused(db, client, bot):
    assert _post(client, telegram_bot.BTN_NOW, secret="nope").status_code == 403
    assert bot == []


def test_buttons_answer_owner_only(db, client, bot, monkeypatch):
    import os
    monkeypatch.setattr(os, "getloadavg", lambda: (0.1, 0.1, 0.1))
    from django.core.cache import cache
    cache.set(telegram_bot.CHAT_KEY, "555", None)
    assert _post(client, telegram_bot.BTN_NOW, chat=999).status_code == 200
    assert bot == []                                   # чужой чат: молчим
    _post(client, telegram_bot.BTN_NOW)
    method, payload = bot[-1]
    assert method == "sendMessage" and payload["chat_id"] == "555"
    assert payload["text"].startswith("✅ Сайт работает нормально") and "запросов в работе 0 из 60" in payload["text"]
    assert payload["reply_markup"]["keyboard"][0][0]["text"] == telegram_bot.BTN_NOW
    _post(client, telegram_bot.BTN_DAY)
    assert "Итог дня на" in bot[-1][1]["text"] and "Открытий страниц" in bot[-1][1]["text"]
    _post(client, "привет")
    assert "Кнопки внизу" in bot[-1][1]["text"]


def test_check_button_opens_main_pages(db, client, bot):
    from django.core.cache import cache
    from apps.analytics.speed_views import PROBE_LOCK
    cache.set(telegram_bot.CHAT_KEY, "555", None)
    cache.delete(PROBE_LOCK)
    _post(client, telegram_bot.BTN_CHECK)
    text = bot[-1][1]["text"]
    assert text.startswith("🔎 Проверка страниц") and "Главная" in text and "Рекорды" in text
    _post(client, "/check")                             # второй раз в ту же минуту: показываем прошлую
    assert "меньше минуты назад" in bot[-1][1]["text"]


def test_stranger_does_not_become_owner_when_none_known(db, client, bot):
    """Бот умеет /reboot: чат администратора не захватывается первым написавшим (например, после очистки Redis)."""
    from django.core.cache import cache
    cache.delete(telegram_bot.CHAT_KEY)
    sent = len(bot)
    _post(client, "/start", chat=777)
    assert cache.get(telegram_bot.CHAT_KEY) is None and len(bot) == sent


def test_setup_sets_webhook_and_commands(db, bot):
    from django.core.cache import cache
    cache.set(telegram_bot.CHAT_KEY, "555", None)
    cache.delete(telegram_bot.KEYBOARD_KEY)
    res = telegram_bot.setup("portal.example")
    methods = {m: p for m, p in bot}
    assert res["ok"] and methods["setWebhook"]["url"] == "https://portal.example/tg/hook/"
    assert methods["setWebhook"]["secret_token"] == telegram_bot.secret("123:abc")
    assert [c["command"] for c in methods["setMyCommands"]["commands"]] == ["now", "day", "check", "server", "reboot"]
    assert methods["sendMessage"]["reply_markup"] == telegram_bot.KEYBOARD


def test_check_marks_one_open_not_like_average(monkeypatch):
    from apps.analytics import speed_views
    rows = [{"label": "Онлайн", "ms": 1000, "status": 200}, {"label": "Поиск", "ms": 310, "status": 200},
            {"label": "Медленная", "ms": 2500, "status": 200}, {"label": "Упала", "ms": 50, "status": 500}]
    monkeypatch.setattr(speed_views, "run_probe", lambda host, secure=True: {"at": "x", "rows": rows})
    text = telegram_bot.check_text()
    assert "🟡 Онлайн: 1,00 с" in text and "✅ Поиск: 0,31 с" in text
    assert "🔴 Медленная: 2,50 с" in text and "🔴 Упала: 0,05 с, ответ 500" in text


def test_owner_claimed_only_with_server_code(db, client, bot):
    from django.core.cache import cache
    assert _post(client, "/owner 0000000000", chat=777).status_code == 200
    assert cache.get(telegram_bot.CHAT_KEY) is None and bot == []
    code = telegram_bot.claim_code("123:abc")
    _post(client, f"/owner {code}", chat=777)
    assert cache.get(telegram_bot.CHAT_KEY) == "777"
    assert bot and bot[-1][1]["chat_id"] == "777" and "TELEGRAM_CHAT_ID=777" in bot[-1][1]["text"]


def test_setup_prints_claim_hint_without_chat(db, bot):
    res = telegram_bot.setup("testserver")
    assert res["chat"] is False and telegram_bot.claim_code("123:abc") in res["how"]
