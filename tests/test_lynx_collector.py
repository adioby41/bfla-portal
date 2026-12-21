"""Приём Lynx от Сборщика LIMIT: ключ соревнования, hello/welcome, data/ack, повторы, занятый канал, монитор."""

import base64
import json
from datetime import timedelta
from decimal import Decimal as D
from pathlib import Path

import pytest
from django.contrib.auth import get_user_model
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import Profile
from apps.lynx.models import IngestCursor, LiveAttempt, LiveRun
from apps.lynx.services import ingest, ingest_key
from apps.lynx.services.ingest_session import IngestSession, Refused
from apps.protocols.models import HeatEntry
from tests.test_lynx_ingest import _setup
from tests.test_start_lists import comp  # noqa: F401

FIX = Path(__file__).parent / "fixtures/lynx"


@pytest.fixture(autouse=True)
def _logs(settings, tmp_path):
    settings.LYNX_LOG_DIR = tmp_path


def _hello(s, session="laptop-1", node="Сектор 1", channels=(("field", 1),)):
    return s.hello({"t": "hello", "v": 1, "node": node, "app": "LimitCollector 0.9.101", "session": session,
                    "channels": [{"ch": c, "nb": n} if n else {"ch": c} for c, n in channels]})


def _chunks(name, size=700):
    data = (FIX / name).read_bytes()
    return [data[i:i + size] for i in range(0, len(data), size)]


def _data(s, ch, seq, chunk, nb=None):
    msg = {"t": "data", "ch": ch, "seq": seq, "at": "2026-12-22T11:04:05+03:00", "b64": base64.b64encode(chunk).decode()}
    if nb:
        msg["nb"] = nb
    return s.data(msg)


def _refused(fn, *args):
    with pytest.raises(Refused) as exc:
        fn(*args)
    return exc.value.message


def test_key_hash_only_and_new_key_revokes_old(db, comp):
    key = ingest_key.issue(comp)
    assert ingest_key.KEY_RE.match(key) and key.startswith(f"BFLA-{comp.pk}-")
    comp.refresh_from_db()
    assert comp.lynx_key_hash == ingest_key.digest(key) and key not in comp.lynx_key_hash
    assert ingest_key.find(key) == comp
    assert ingest_key.find(key[:-1] + ("A" if key[-1] != "A" else "B")) is None
    assert ingest_key.find(f"BFLA-{comp.pk + 1}-" + key.split("-")[2]) is None
    assert ingest_key.find("") is None and ingest_key.find("Bearer x") is None
    new = ingest_key.issue(comp)
    assert ingest_key.find(key) is None and ingest_key.find(new) == comp


def test_refusals_bad_key_not_today_not_live(db, comp):
    assert _refused(_hello, IngestSession("BFLA-1-" + "a" * 32))["code"] == "bad_key"
    key = ingest_key.issue(comp)
    comp.start_date = comp.end_date = timezone.localdate() + timedelta(days=8)
    comp.save()
    assert _refused(_hello, IngestSession(key))["code"] == "not_today"
    comp.start_date = comp.end_date = timezone.localdate() + timedelta(days=7)   # за неделю до старта уже можно
    comp.lynx_live = False
    comp.save()
    assert _refused(_hello, IngestSession(key))["code"] == "not_live"


def test_field_stream_through_collector_with_repeats_and_resume(db, comp):
    _setup(comp)
    key = ingest_key.issue(comp)
    s = IngestSession(key)
    welcome = _hello(s)
    assert welcome == {"t": "welcome", "competition": comp.name, "last": {"field:1": 0}}
    chunks = _chunks("fieldlynx_stream_field_events.bin")
    half = len(chunks) // 2
    for n, chunk in enumerate(chunks[:half], 1):
        assert _data(s, "field", n, chunk, nb=1) == {"t": "ack", "ch": "field", "nb": 1, "seq": n}
    # обрыв: тот же ноутбук переподключается, портал говорит, с какого места продолжать
    s2 = IngestSession(key)
    assert _hello(s2)["last"] == {"field:1": half}
    assert _data(s2, "field", half, chunks[half - 1], nb=1)["seq"] == half          # повтор: только ack
    for n, chunk in enumerate(chunks[half:], half + 1):
        _data(s2, "field", n, chunk, nb=1)
    graves = {a.attempt: a for a in LiveAttempt.objects.filter(event_no=15, bib=121)}
    assert graves[1].mark == D("11.11") and graves[1].wind == D("1.3") and graves[4].mark == D("12.36")
    assert IngestCursor.objects.get(session="laptop-1", ch="field", nb=1).last_seq == len(chunks)
    from django.conf import settings
    files = list((Path(settings.LYNX_LOG_DIR) / "ingest").rglob("*.raw"))
    assert len(files) == 1 and files[0].read_bytes() == b"".join(chunks)         # сырой поток без повторов


def test_finish_stream_and_reaction(db, comp, admin_client):
    comp.lynx_live = True
    comp.start_date = comp.end_date = timezone.localdate()
    comp.save()
    s = IngestSession(ingest_key.issue(comp))
    _hello(s, node="Фотофиниш", channels=(("finish", None), ("reaction", None)))
    for n, chunk in enumerate(_chunks("finishlynx_results_stream.bin", 555), 1):
        assert _data(s, "finish", n, chunk) == {"t": "ack", "ch": "finish", "seq": n}
    run = LiveRun.objects.get(event_no=1, round=1, heat=1)
    assert [r["bib"] for r in run.rows] == [77, 204, 75, 194]
    # реакция: каждое сообщение Сборщика — законченный блок RIF (CRLF, UTF-8), сразу в забег
    admin_client.post(reverse("protocols:build", args=[comp.pk]))
    run60 = comp.events.get(discipline__code="run-60")
    run60.lynx_number = 9
    run60.save()
    item = HeatEntry.objects.filter(heat__event=run60, heat__number=1).select_related("entry_row").first()
    item.entry_row.bib = 701
    item.entry_row.save()
    _data(s, "reaction", 1, "9,1,1,Бег 60\r\n,701,99,Один,А,Т,0.095\r\n".encode())
    item.refresh_from_db()
    assert item.reaction == D("0.095")
    _data(s, "reaction", 2, "9,1,1,Бег 60\r\n,701,99,Один,А,Т,0.131".encode())   # реакция изменилась, без перевода строки
    item.refresh_from_db()
    assert item.reaction == D("0.131")
    assert s.feeder._decoders.get(("reaction", 0)) is None       # для реакции ничего не копится


def test_channel_busy_then_free_after_a_minute(db, comp):
    _setup(comp)
    key = ingest_key.issue(comp)
    _hello(IngestSession(key), session="laptop-a", node="Сектор 1")
    err = _refused(_hello, IngestSession(key), "laptop-b", "Ноутбук Б")
    assert err == {"t": "error", "code": "channel_busy", "ch": "field", "nb": 1, "by": "Сектор 1"}
    assert _hello(IngestSession(key), "laptop-c", "Сектор 2", (("field", 2),))["last"] == {"field:2": 0}
    IngestCursor.objects.filter(session="laptop-a").update(last_seen=timezone.now() - timedelta(seconds=61))
    assert _hello(IngestSession(key), "laptop-b", "Ноутбук Б")["last"] == {"field:1": 0}   # свой seq с 1


def test_heartbeat_closes_revoked_key_and_disabled_reception(db, comp):
    _setup(comp)
    key = ingest_key.issue(comp)
    s = IngestSession(key)
    _hello(s)
    s.heartbeat()
    comp.lynx_live = False
    comp.save()
    assert _refused(s.heartbeat)["code"] == "not_live"
    comp.lynx_live = True
    comp.save()
    ingest_key.issue(comp)
    assert _refused(s.heartbeat)["code"] == "bad_key"


def test_bad_messages(db, comp):
    _setup(comp)
    s = IngestSession(ingest_key.issue(comp))
    assert _refused(_data, s, "field", 1, b"x", 1)["code"] == "bad_hello"         # data до hello
    _hello(s)
    assert _refused(s.data, {"t": "data", "ch": "field", "nb": 1, "seq": 1, "b64": "!!"})["code"] == "bad_data"
    assert _refused(_data, s, "field", 1, b"x" * (64 * 1024 + 1), 1)["code"] == "bad_data"
    assert _refused(_data, s, "field", 1, b"x", 16)["code"] == "bad_channel"
    assert _refused(_data, s, "video", 1, b"x")["code"] == "bad_channel"


def test_old_ports_switch(db, comp):
    _setup(comp)
    comp.lynx_ports = False
    comp.save()
    router = ingest.Router()
    for chunk in _chunks("fieldlynx_stream_field_events.bin"):
        router.feed(2001, "10.0.0.1:1", chunk)
    assert not LiveAttempt.objects.exists()                     # старые порты выключены: только через Сборщик


def test_secretary_page_key_once_and_monitor(db, client, comp):
    _setup(comp)
    User = get_user_model()
    sec, other = User.objects.create_user("sec", password="x-test-123"), User.objects.create_user("o", password="x")
    for u in (sec, other):
        Profile.objects.create(user=u, role=Profile.Role.ORGANIZER)
    comp.secretaries.add(sec)
    url = reverse("lynx:ingest", args=[comp.pk])
    client.force_login(other)
    assert client.get(url).status_code == 403
    client.force_login(sec)
    page = client.post(url, {"action": "key"}).content.decode()
    comp.refresh_from_db()
    key = next(w for w in page.replace('"', " ").split() if w.startswith(f"BFLA-{comp.pk}-"))
    assert ingest_key.find(key) == comp
    assert key not in client.get(url).content.decode()                  # целиком только сразу после выпуска
    _hello(IngestSession(key), session="a", node="Сектор 1")
    _refused(_hello, IngestSession(key), "b", "Ноутбук Б")
    rows = client.get(url, HTTP_HX_REQUEST="true").content.decode()
    assert "Сектор 1" in rows and "на связи" in rows and "отказано: канал занят «Сектор 1»" in rows
    client.post(url, {"action": "settings", "lynx_live": "on"})
    comp.refresh_from_db()
    assert comp.lynx_live and not comp.lynx_ports


@pytest.mark.django_db(transaction=True)
def test_websocket_end_to_end(comp):
    """Настоящий WebSocket: без ключа отказ, с ключом hello → welcome, data → ack. Origin не нужен."""
    from asgiref.sync import async_to_sync
    from channels.testing import WebsocketCommunicator

    from config.asgi import application

    _setup(comp)
    key = ingest_key.issue(comp)

    async def run():
        bad = WebsocketCommunicator(application, "/ws/lynx-ingest/", headers=[(b"authorization", b"Bearer nope")])
        await bad.connect()
        assert json.loads(await bad.receive_from()) == {"t": "error", "code": "bad_key"}
        await bad.disconnect()
        ws = WebsocketCommunicator(application, "/ws/lynx-ingest/",
                                   headers=[(b"authorization", f"Bearer {key}".encode())])
        assert (await ws.connect())[0]
        await ws.send_to(text_data=json.dumps({"t": "hello", "v": 1, "node": "Сектор 1", "session": "s1",
                                               "channels": [{"ch": "field", "nb": 1}]}))
        assert json.loads(await ws.receive_from())["t"] == "welcome"
        await ws.send_to(text_data=json.dumps({"t": "data", "ch": "field", "nb": 1, "seq": 1,
                                               "b64": base64.b64encode(b"abc").decode()}))
        assert json.loads(await ws.receive_from()) == {"t": "ack", "ch": "field", "nb": 1, "seq": 1}
        await ws.disconnect()

    async_to_sync(run)()


def test_monitor_lists_keys_of_own_competitions(db, client, comp):
    User = get_user_model()
    sec = User.objects.create_user("sec2", password="x-test-123")
    Profile.objects.create(user=sec, role=Profile.Role.ORGANIZER)
    today = timezone.localdate()
    comp.start_date, comp.end_date = today, today + timedelta(days=1)
    comp.save()
    comp.secretaries.add(sec)
    client.force_login(sec)
    page = client.get(reverse("lynx:monitor")).content.decode()
    assert "Ключи для Сборщиков LIMIT" in page and reverse("lynx:ingest", args=[comp.pk]) in page



def test_test_key_accepts_any_day_and_writes_nothing(db, client, comp):
    from apps.lynx.models import IngestTestFeed
    from apps.lynx.services import ingest_test

    assert _refused(_hello, ingest_test.TestSession("BFLA-TEST-nope"))["code"] == "bad_key"
    key = ingest_test.issue()
    s = ingest_test.open_session(key)
    assert isinstance(s, ingest_test.TestSession) and s.valid
    assert _hello(s)["t"] == "welcome"
    line = "Results;1;100;1;1;1;Тест;\r\n"
    assert _data(s, "field", 1, line.encode("utf-16-le"), nb=1)["seq"] == 1
    assert _data(s, "field", 1, b"repeat", nb=1)["seq"] == 1                    # повтор: только ack
    feed = IngestTestFeed.objects.get()
    assert feed.packets == 1 and "Тест" in feed.tail and feed.node == "Сектор 1"
    assert not LiveAttempt.objects.exists() and not LiveRun.objects.exists() and not IngestCursor.objects.exists()
    User = get_user_model()
    u = User.objects.create_user("org9", password="x-test-123")
    Profile.objects.create(user=u, role=Profile.Role.ORGANIZER)
    client.force_login(u)
    page = client.get(reverse("lynx:monitor")).content.decode()
    assert key in page and "Тест" in page
    client.post(reverse("lynx:test_key"), {"action": "issue"})
    assert _refused(s.heartbeat)["code"] == "bad_key"                          # старый ключ отозван
    assert not IngestTestFeed.objects.exists()


def test_test_key_text_has_no_nul_for_cyrillic_utf16():
    """Кусок UTF-16 с кириллицей почти без нулевых байтов: раньше декодировался как cp1251 с \\x00,
    PostgreSQL не принимал его в tail — приём падал и Сборщик переподключался без конца."""
    from apps.lynx.services.ingest_test import text
    chunk = "1;2;ПЁТРОВ;ГРО;7.12\r\n".encode("utf-16-le")
    out = text(chunk)
    assert "\x00" not in out and "ПЁТРОВ" in out
    assert "\x00" not in text("ИВАНОВ ПЕТРОВ СИДОРОВ".encode("utf-16-le")[1:])   # кусок с нечётного байта
    assert "\x00" not in text(b"abc\x00def")


def test_test_key_shows_attempt_timer_from_field_board(db, client):
    from apps.lynx.models import IngestTestFeed
    from apps.lynx.services import field_stream as fs
    from apps.lynx.services import ingest_test

    key = ingest_test.issue()
    s = ingest_test.TestSession(key)
    _hello(s, channels=(("field_board", 1),))
    data = (FIX / "fieldlynx_board_attempt_timer.bin").read_bytes()
    expected = [r.text.strip() for r in map(fs.parse_frame, fs.StreamDecoder().feed(data)) if isinstance(r, fs.TimerRow)]
    assert expected
    for seq, chunk in enumerate(_chunks("fieldlynx_board_attempt_timer.bin", 333), 1):
        _data(s, "field_board", seq, chunk, nb=1)
    feed = IngestTestFeed.objects.get()
    assert feed.timer == expected[-1] and feed.timer_at
    User = get_user_model()
    u = User.objects.create_user("org8", password="x-test-123")
    Profile.objects.create(user=u, role=Profile.Role.ORGANIZER)
    client.force_login(u)
    assert "Таймер" in client.get(reverse("lynx:test_key")).content.decode()


def test_test_key_shows_how_portal_parsed_field_data(db):
    from apps.lynx.models import IngestTestFeed
    from apps.lynx.services import ingest_test

    s = ingest_test.TestSession(ingest_test.issue())
    _hello(s, channels=(("field", 1),))
    for seq, chunk in enumerate(_chunks("fieldlynx_stream_field_events.bin", 400), 1):
        _data(s, "field", seq, chunk, nb=1)
    lines = ingest_test.parsed("field", IngestTestFeed.objects.get().tail)
    assert lines and all(line.startswith("вид ") for line in lines)
    assert any("попытка" in line for line in lines)


def test_lost_chunks_are_read_back_from_raw_stream(db, comp, monkeypatch):
    """21.12.2026: кусок сохранён в сырой поток, но разбор сорвался (перезапуск, обрыв базы) — попытки нет в базе.
    При переподключении Сборщика и на проверке связи портал сам дочитывает её из сырого потока."""
    _setup(comp)
    key = ingest_key.issue(comp)
    s = IngestSession(key)
    _hello(s)
    chunks = _chunks("fieldlynx_stream_field_events.bin")
    real = ingest.handle_role
    half = len(chunks) // 2
    monkeypatch.setattr(ingest, "handle_role", lambda *a: (_ for _ in ()).throw(RuntimeError("база недоступна")))
    for n, chunk in enumerate(chunks[:half], 1):
        _data(s, "field", n, chunk, nb=1)                    # ack есть, сырой поток записан, в базе пусто
    monkeypatch.setattr(ingest, "handle_role", real)
    assert not LiveAttempt.objects.exists() and s.replay_due
    s.heartbeat()                                            # проверка связи: сверка дочитала то, что потерялось
    assert LiveAttempt.objects.exists() and not s.replay_due
    LiveAttempt.objects.filter(event_no=15, bib=121, attempt=1).delete()
    LiveAttempt.objects.filter(event_no=15, bib=121, attempt=2).update(mark=D("9.99"))   # правку в базе не трогаем
    s2 = IngestSession(key)
    _hello(s2)                                               # переподключение: снова сверка
    for n, chunk in enumerate(chunks[half:], half + 1):
        _data(s2, "field", n, chunk, nb=1)
    graves = {a.attempt: a for a in LiveAttempt.objects.filter(event_no=15, bib=121)}
    assert graves[1].mark == D("11.11") and graves[1].wind == D("1.3") and graves[4].mark == D("12.36")
    assert graves[2].mark == D("9.99")


def test_reconcile_adds_missing_runs(db, comp):
    from apps.lynx.services import raw_replay

    comp.lynx_live = True
    comp.start_date = comp.end_date = timezone.localdate()
    comp.save()
    s = IngestSession(ingest_key.issue(comp))
    _hello(s, node="Фотофиниш", channels=(("finish", None),))
    for n, chunk in enumerate(_chunks("finishlynx_results_stream.bin", 555), 1):
        _data(s, "finish", n, chunk)
    count = LiveRun.objects.count()
    LiveRun.objects.filter(event_no=1, round=1, heat=1).delete()
    assert raw_replay.reconcile(comp)["runs"] == 1 and LiveRun.objects.count() == count
    assert raw_replay.reconcile(comp) == {"attempts": 0, "runs": 0}


def test_arrival_log_next_to_raw_stream(db, comp):
    """Журнал прихода: время каждого куска и что в нём было (Дима 21.12: «сделай лог, когда пришли сырые данные»)."""
    from django.conf import settings

    _setup(comp)
    s = IngestSession(ingest_key.issue(comp))
    _hello(s)
    for n, chunk in enumerate(_chunks("fieldlynx_stream_field_events.bin"), 1):
        _data(s, "field", n, chunk, nb=1)
    [log] = list((Path(settings.LYNX_LOG_DIR) / "ingest").rglob("*.log"))
    text = log.read_text(encoding="utf-8")
    assert log.with_suffix(".raw").exists() and "#1 " in text and "вид 15/" in text and "№ 121 попытка 1: 11.11" in text
