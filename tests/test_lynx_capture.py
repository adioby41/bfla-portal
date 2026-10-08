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
    assert ports.describe(2001).startswith("FieldLynx, ноутбук 1") and ports.describe(2011).startswith("FinishLynx")
    assert ports.describe(2012).startswith("Реакция") and ports.describe(2031).startswith("FinishLynx: табло")
    assert len(ports.PORTS) == 15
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
    assert "FinishLynx: результаты забега" in page and "9.9.9.9:1" in page and "Results;1;60m" in page
    assert client.get(reverse("lynx:monitor")).status_code == 302          # без входа на страницу входа
