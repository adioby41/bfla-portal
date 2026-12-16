"""Проверки API голосования vote.bfla.eu (deploy/vote-api/server.py): подпись Telegram и один голос в номинации."""
import hashlib
import hmac
import importlib
import json
import sys
import time
from pathlib import Path

import pytest

API_DIR = Path(__file__).resolve().parent.parent / "deploy" / "vote-api"


@pytest.fixture
def vote(tmp_path, monkeypatch):
    site = tmp_path / "site"
    site.mkdir()
    (site / "nominations.json").write_text(json.dumps({"nominations": [
        {"id": "m", "title": "Легкоатлет года", "nominees": [{"id": "a", "name": "А"}, {"id": "b", "name": "Б"}]},
    ]}), encoding="utf-8")
    monkeypatch.setenv("VOTE_BOT_TOKEN", "123:TEST")
    monkeypatch.setenv("VOTE_SITE", str(site))
    monkeypatch.setenv("VOTE_DB", str(tmp_path / "v.db"))
    monkeypatch.setenv("VOTE_START", "2000-01-01T00:00:00+00:00")
    monkeypatch.setenv("VOTE_END", "2100-01-01T00:00:00+00:00")
    monkeypatch.syspath_prepend(str(API_DIR))
    sys.modules.pop("server", None)
    return importlib.import_module("server")


D42, D43, D44 = "dev42-aaaaaaaaaaaa", "dev43-bbbbbbbbbbbb", "dev44-cccccccccccc"


def signed(data, token="123:TEST"):
    check = "\n".join(f"{k}={data[k]}" for k in sorted(data))
    key = hashlib.sha256(token.encode()).digest()
    return {**data, "hash": hmac.new(key, check.encode(), hashlib.sha256).hexdigest()}


def test_telegram_signature(vote):
    good = signed({"id": 42, "first_name": "Тест", "auth_date": int(time.time())})
    assert vote.check_telegram(good) == 42
    assert vote.check_telegram({**good, "id": 43}) is None
    assert vote.check_telegram(signed({"id": 42, "auth_date": int(time.time())}, token="999:OTHER")) is None
    old = signed({"id": 42, "auth_date": int(time.time()) - 2 * 86400})
    assert vote.check_telegram(old) is None


def test_session_cookie(vote):
    s = vote.make_session(42)
    assert vote.read_session(s) == 42
    assert vote.read_session(s[:-1] + ("0" if s[-1] != "0" else "1")) is None
    assert vote.read_session("42.9999999999.bad") is None


def test_one_vote_per_nomination(vote):
    assert vote.cast_vote(42, "m", "a", device=D42) == (True, "")
    ok, msg = vote.cast_vote(42, "m", "b", device=D42)
    assert not ok and "уже" in msg
    assert vote.cast_vote(43, "m", "b", device=D43) == (True, "")
    assert vote.cast_vote(44, "m", "zzz", device=D44)[0] is False
    r = vote.results()
    assert r["voters"] == 2 and r["nominations"][0]["total"] == 2


def test_voting_window(vote, monkeypatch):
    monkeypatch.setattr(vote, "START", "2099-01-01T00:00:00+00:00")
    ok, msg = vote.cast_vote(42, "m", "a", device=D42)
    assert not ok and "не началось" in msg


def test_admin_session_cookie(vote, monkeypatch):
    monkeypatch.setattr(vote, "ADMIN_PASSWORD", "secret1")
    c = vote.make_admin_session()
    assert vote.read_admin_session(c)
    assert not vote.read_admin_session("1.bad")
    assert not vote.read_admin_session(vote.make_admin_session(now=time.time() - 8 * 86400))
    monkeypatch.setattr(vote, "ADMIN_PASSWORD", "changed")
    assert not vote.read_admin_session(c)


def test_keep_alive_after_unread_post(vote):
    """HTTP/1.1: после POST, тело которого не нужно (выход, чужой сайт), следующий запрос в том же соединении работает."""
    import http.client
    import threading

    vote.db()
    srv = vote.Server(("127.0.0.1", 0), vote.Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        c = http.client.HTTPConnection("127.0.0.1", srv.server_address[1], timeout=5)
        c.request("POST", "/api/logout", body=json.dumps({"x": "y" * 500}), headers={"Content-Type": "application/json"})
        assert c.getresponse().read()
        c.request("POST", "/api/vote", body="{}", headers={"Origin": "https://evil.example"})
        r = c.getresponse()
        r.read()
        assert r.status == 403
        c.request("GET", "/api/state")
        r = c.getresponse()
        assert r.status == 200 and json.loads(r.read())["configured"] is True
    finally:
        srv.shutdown()
        srv.server_close()


def test_rate_limit_keys_are_cleaned(vote):
    vote._hits["old"] = [time.time() - 7200]
    vote._hits_gc[0] = 0
    assert vote.limited("new", 5, 600) is False
    assert "old" not in vote._hits and "new" in vote._hits


def test_one_account_per_device(vote):
    noms = json.loads((Path(vote.SITE) / "nominations.json").read_text(encoding="utf-8"))
    noms["nominations"].append({"id": "w", "title": "Легкоатлетка года", "nominees": [{"id": "c", "name": "В"}]})
    (Path(vote.SITE) / "nominations.json").write_text(json.dumps(noms), encoding="utf-8")
    dev = "phone-1234567890ab"
    assert vote.cast_vote(42, "m", "a", device=dev) == (True, "")
    assert vote.cast_vote(42, "w", "c", device=dev) == (True, "")  # тот же аккаунт: все номинации
    ok, msg = vote.cast_vote(43, "m", "b", device=dev)
    assert not ok and "устройства" in msg
    assert vote.cast_vote(43, "w", "c", device=dev)[0] is False
    assert vote.cast_vote(43, "m", "b", device="")[0] is False  # без метки не принимаем
    assert vote.cast_vote(43, "m", "b", device="other-123456789012") == (True, "")
    assert vote.results()


def test_old_db_gets_device_column(tmp_path, vote, monkeypatch):
    import sqlite3
    path = tmp_path / "old.db"
    c = sqlite3.connect(path)
    c.execute("CREATE TABLE votes(tg_id INTEGER NOT NULL, nomination TEXT NOT NULL, nominee TEXT NOT NULL, created_at REAL NOT NULL, ip TEXT, ua TEXT, PRIMARY KEY(tg_id, nomination))")
    c.execute("INSERT INTO votes VALUES(1,'m','a',1,'','')")
    c.commit(); c.close()
    monkeypatch.setattr(vote, "DB_PATH", str(path))
    monkeypatch.setattr(vote, "_conn", None)
    assert vote.cast_vote(2, "m", "b", device="dev2-123456789012") == (True, "")
    assert vote.results()


def test_test_window(vote, monkeypatch):
    monkeypatch.setattr(vote, "START", "2100-01-01T00:00:00+00:00")
    monkeypatch.setattr(vote, "END", "2100-02-01T00:00:00+00:00")
    assert vote.window_state()[0] is False
    monkeypatch.setattr(vote, "TEST_START", "2000-01-01T00:00:00+00:00")
    monkeypatch.setattr(vote, "TEST_END", "2099-01-01T00:00:00+00:00")
    assert vote.window_state() == (True, "")
    st = vote.state(None)
    assert st["test"] and st["end"] == "2099-01-01T00:00:00+00:00"
    monkeypatch.setattr(vote, "TEST_END", "2001-01-01T00:00:00+00:00")
    assert vote.window_state()[0] is False and vote.state(None)["start"] == vote.START


def test_purge_before(vote):
    assert vote.cast_vote(42, "m", "a", device="dev42-aaaaaaaaaaaa") == (True, "")
    assert vote.cast_vote(43, "m", "b", device="dev43-bbbbbbbbbbbb") == (True, "")
    vote.db().execute("UPDATE votes SET created_at=1000 WHERE tg_id=42")
    vote.db().execute("UPDATE devices SET created_at=1000 WHERE tg_id=42")
    assert vote.purge_before("1970-01-01T00:50:00+00:00") == 1  # 3000 с
    assert vote.user_votes(42) == {} and vote.user_votes(43) == {"m": "b"}
    # устройство тестового голоса освобождено
    assert vote.cast_vote(44, "m", "a", device="dev42-aaaaaaaaaaaa") == (True, "")


def test_annulled_votes_not_counted(vote, monkeypatch):
    assert vote.cast_vote(1, "m", "a", device=D42)[0]
    assert vote.cast_vote(2, "m", "a", device=D43)[0]
    assert vote.cast_vote(3, "m", "b", device=D44)[0]
    monkeypatch.setattr(vote, "ANNUL", vote.parse_annul("2:m, bad, 99:m"))
    r = next(n for n in vote.results()["nominations"] if n["id"] == "m")
    assert r["total"] == 2 and r["annulled"] == 1
    assert {x["id"]: x["votes"] for x in r["nominees"]} == {"a": 1, "b": 1}
    people = {p["tg_id"]: p for p in vote.ballots()["people"]}
    assert people[2]["votes"]["m"].endswith("(снят)") and not people[1]["votes"]["m"].endswith("(снят)")
    assert not vote.cast_vote(2, "m", "b", device=D43)[0]   # заново проголосовать нельзя
