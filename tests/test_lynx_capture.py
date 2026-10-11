"""Тестовый приёмник Lynx: пишет всё пришедшее на порт в лог, ведёт статус портов, страница для администратора."""

import asyncio
import socket
from datetime import datetime

from django.urls import reverse

from apps.lynx.services import capture, ports


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def test_port_map_and_parse():
    assert "FieldLynx, ноутбук 1: результаты" in ports.describe(2001) and "FinishLynx: стартовые и результаты" in ports.describe(2011)
    assert "Реакция" in ports.describe(2012) and "FinishLynx: часы" in ports.describe(2031) and "[группа 2]" in ports.describe(2101)
    assert len(ports.PORTS) == 15 * ports.GROUPS
    assert ports.parse_ports("2001-2003, 2011,2011") == [2001, 2002, 2003, 2011]


def test_printable_shows_control_chars_and_cyrillic():
    data = "\x02LayoutDraw;1;Individual;OFFICIAL\r\n1;1;88;Дудинский;Гродненская;7,81\x03".encode("cp1251")
    text = capture.printable(data)
    assert text.startswith("<02>LayoutDraw") and "<0D>\n" in text and "Дудинский" in text and text.endswith("<03>")


def test_recorder_writes_raw_log_and_status(tmp_path):
    rec = capture.Recorder(tmp_path)
    now = datetime(2027, 2, 20, 15, 18, 1)
    rec.connection(2001, "1.2.3.4:5000", True, now)
    rec.record(2001, "1.2.3.4:5000", b"abc\x03", now)
    rec.record(2001, "1.2.3.4:5000", b"def", now)
    raw, log = capture.log_files(tmp_path, 2001, "2027-02-20")
    assert raw.read_bytes() == b"abc\x03def"
    assert "[15:18:01.000] 1.2.3.4:5000 +4 байт" in log.read_text(encoding="utf-8")
    status = capture.read_status(tmp_path)["2001"]
    assert status["packets"] == 2 and status["bytes"] == 7 and status["connected"] is True
    assert "abc<03>" in capture.tail(tmp_path, 2001, "2027-02-20")


def test_serve_receives_from_two_ports(tmp_path):
    p1, p2 = _free_port(), _free_port()
    rec = capture.Recorder(tmp_path)

    async def scenario():
        stop, started = asyncio.Event(), asyncio.Event()
        task = asyncio.create_task(capture.serve([p1, p2], "127.0.0.1", rec, stop, started, log=lambda m: None))
        await started.wait()
        for port, payload in ((p1, b"field-1\r\n"), (p2, b"finish\r\n")):
            _, writer = await asyncio.open_connection("127.0.0.1", port)
            writer.write(payload)
            await writer.drain()
            writer.close()
            await writer.wait_closed()
        await asyncio.sleep(0.2)
        stop.set()
        await task

    asyncio.run(scenario())
    status = capture.read_status(tmp_path)
    assert status[str(p1)]["bytes"] == 9 and status[str(p2)]["bytes"] == 8
    assert status[str(p1)]["connected"] is False                     # соединение закрылось


def test_monitor_page_for_federation_admin_only(admin_client, client, settings, tmp_path, db):
    settings.LYNX_LOG_DIR = tmp_path
    rec = capture.Recorder(tmp_path)
    rec.record(2011, "9.9.9.9:1", "Results;1;60m".encode())
    page = admin_client.get(reverse("lynx:monitor") + f"?day={datetime.now():%Y-%m-%d}").content.decode()
    assert "FinishLynx: стартовые и результаты" in page and "9.9.9.9:1" in page
    assert "Results;1;60m" not in page                      # содержимое пакетов на странице не показываем
    assert client.get(reverse("lynx:monitor")).status_code == 302          # без входа на страницу входа


def test_utf16_stream_from_fieldlynx_is_readable_even_when_split(tmp_path):
    """Настоящая запись FieldLynx (прыжок в длину, 08.10.2026): UTF-16LE, пакеты <01>R<02>…<03><04>, поля через <05>."""
    from pathlib import Path

    data = (Path(__file__).parent / "fixtures/lynx/fieldlynx_stream_long_jump.bin").read_bytes()
    rec = capture.Recorder(tmp_path)
    now = datetime(2026, 10, 8, 19, 30)
    for i in range(0, len(data), 333):                     # куски нечётной длины, как приходят по сети
        rec.record(2001, "1.1.1.1:1", data[i:i + 333], now)
    text = capture.tail(tmp_path, 2001, "2026-10-08", chars=100000)
    assert "<01>R<02>Unofficial<05>Long Jump Women" in text and "Starlie Graves" in text and "Гродненская" in text
    assert "<00>" not in text


def test_monitor_is_open_to_secretary_but_not_to_representative(client, settings, tmp_path, db):
    from django.contrib.auth import get_user_model

    from apps.accounts.models import Organization, Profile

    settings.LYNX_LOG_DIR = tmp_path
    user_model = get_user_model()
    sec = user_model.objects.create_user("sec_lynx", password="x")
    Profile.objects.create(user=sec, role=Profile.Role.ORGANIZER)
    rep = user_model.objects.create_user("rep_lynx", password="x")
    Profile.objects.create(user=rep, organization=Organization.objects.get(name="Брестская область"))
    client.force_login(sec)
    assert client.get(reverse("lynx:monitor")).status_code == 200
    assert "Приёмник Lynx" in client.get(reverse("competitions:manage")).content.decode()
    client.force_login(rep)
    assert client.get(reverse("lynx:monitor")).status_code == 403


def test_counters_reset_at_midnight_but_connection_stays(tmp_path):
    from datetime import datetime as dt

    rec = capture.Recorder(tmp_path)
    rec.connection(2001, "1.1.1.1:1", True, dt(2026, 10, 8, 23, 59, 50))
    rec.record(2001, "1.1.1.1:1", b"abc", dt(2026, 10, 8, 23, 59, 55))
    rec.record(2001, "1.1.1.1:1", b"de", dt(2026, 10, 8, 23, 59, 59))
    item = capture.read_status(tmp_path, today="2026-10-08")["2001"]
    assert (item["packets"], item["bytes"]) == (2, 5) and item["last_at"].startswith("2026-10-08T23:59")
    # наступил новый день, пакетов ещё нет: страница показывает нули, соединение остаётся «на связи»
    idle = capture.read_status(tmp_path, today="2026-10-09")["2001"]
    assert (idle["packets"], idle["bytes"]) == (0, 0) and "last_at" not in idle and idle["connected"] is True
    # первый пакет нового дня обнуляет счётчик в самом файле состояния
    rec.record(2001, "1.1.1.1:1", b"x", dt(2026, 10, 9, 0, 0, 3))
    item = capture.read_status(tmp_path, today="2026-10-09")["2001"]
    assert (item["packets"], item["bytes"]) == (1, 1) and item["last_at"].startswith("2026-10-09T00:00")
    assert capture.read_status(tmp_path, today="2026-10-10")["2001"]["packets"] == 0
