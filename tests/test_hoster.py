"""hoster API: ресурсы сервера в боте, совет при перегрузке, перезагрузка только по коду."""
import json

import pytest

from apps.analytics import health, hoster, telegram_bot

VM = {"id": "309475", "name": "bfla-portal", "status": "on",
      "resources": {"general": {"cpu": 4, "ram": 4294967296}}, "consumption": {"hour": 0.26, "day": 6.24, "month": 189.801}}
OTHER = {"id": "100629", "name": "runin.by", "status": "on", "resources": {"general": {"cpu": 1, "ram": 2147483648}}}


@pytest.fixture
def api(settings, monkeypatch):
    from django.core.cache import cache
    settings.HOSTER_ACCESS_KEY, settings.HOSTER_SECRET_KEY = "ak", "sk"
    for k in (hoster.TOKEN_KEY, hoster.VM_KEY, telegram_bot.REBOOT_KEY):
        cache.delete(k)
    calls = []

    def fake(method, path, headers):
        calls.append((method, path))
        if path == "/service/account/create/token":
            assert headers == {"Access-Key": "ak", "Secret-Key": "sk"}
            return {"payload": {"accessToken": "tok"}}
        assert headers == {"Access-Token": "tok"}
        if path == "/cloud/orders":
            return {"payload": {"orders": [{"id": 13800, "balance": "1671.77"}]}}   # как отвечает hoster.by
        if path == "/cloud/orders/13800/vm":
            return {"payload": {"vm": [OTHER, VM]}}
        if path.endswith("/reboot"):
            return {"statusCode": "ok", "codeList": {"success": ["virtual_machine_success_action_reboot"]}}
        raise AssertionError(path)

    monkeypatch.setattr(hoster, "_request", fake)
    return calls


def test_vm_info_finds_portal_server(db, api):
    info = hoster.vm_info()
    assert info == {"order": 13800, "id": 309475, "name": "bfla-portal", "status": "on", "cpu": 4, "ram_gb": 4.0,
                    "hour": 0.26, "month": 189.801}
    assert hoster.recommend(info) == (6, 6)
    n = len(api)
    hoster.vm_info()                       # второй раз из кеша, к хостеру не ходим
    assert len(api) == n
    assert "4 ядер, 4 ГБ" in hoster.summary(info) and "0,26 BYN в час" in hoster.summary(info)


def test_disabled_without_keys(db, settings):
    settings.HOSTER_ACCESS_KEY = ""
    assert hoster.vm_info() is None
    assert "не заданы" in telegram_bot.server_text()
    assert "не заданы" in telegram_bot.reboot_ask()


def test_alert_about_load_recommends_more_cores(db, api):
    v = {"level": "warn", "items": [{"level": "warn", "key": "busy", "title": "Сервер загружен", "text": "",
                                     "advice": "стоит добавить ядра у хостера."}]}
    text = health.alert_text(v)
    assert "Сейчас 4 ядер / 4 ГБ. Рекомендую 6 ядер / 6 ГБ" in text and "«поставь 6/6»" in text


def test_reboot_needs_code(db, api):
    assert "Ядра и память меняются только" in telegram_bot.reply_for(telegram_bot.BTN_SERVER)
    ask = telegram_bot.reply_for("/reboot")
    from django.core.cache import cache
    code = cache.get(telegram_bot.REBOOT_KEY)
    assert code in ask and not any(p.endswith("/reboot") for _, p in api)
    wrong = "0000" if code != "0000" else "1111"
    assert "отменил" in telegram_bot.reply_for(wrong)
    assert telegram_bot.reply_for(code).startswith("Кнопки внизу")   # после отмены код уже не действует
    assert not any(p.endswith("/reboot") for _, p in api)
    telegram_bot.reply_for("/reboot")
    code = cache.get(telegram_bot.REBOOT_KEY)
    assert "перезагружается" in telegram_bot.reply_for(code)
    assert ("PATCH", "/cloud/orders/13800/vm/309475/reboot") in api


def test_other_message_cancels_reboot(db, api):
    from django.core.cache import cache
    telegram_bot.reply_for("/reboot")
    telegram_bot.reply_for(telegram_bot.BTN_DAY)
    assert cache.get(telegram_bot.REBOOT_KEY) is None
