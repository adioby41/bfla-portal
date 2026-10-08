"""Тестовый приёмник Lynx: всё, что пришло на порт, пишется в лог как есть, чтобы по записи написать разбор.

Для каждого порта и дня два файла: <день>-port<порт>.raw (байты как пришли) и .log (читаемый текст с временем и адресом).
Управляющие символы (STX, ETX и т.п.) в .log видны как <02>, <03>. Состояние портов лежит в status.json.
"""

from __future__ import annotations

import asyncio
import json
from datetime import datetime
from pathlib import Path

from . import ports as port_map


def looks_utf16(data: bytes) -> bool:
    """FieldLynx шлёт текст в UTF-16LE: каждый второй байт нулевой (для латиницы и цифр)."""
    sample = data[:400]
    if len(sample) < 4:
        return False
    odd = sample[1::2]
    return odd.count(0) >= len(odd) * 0.4


def decode(data: bytes) -> str:
    """Lynx на Windows шлёт UTF-16LE, UTF-8 или cp1251: определяем и пробуем по очереди."""
    if looks_utf16(data):
        return data.decode("utf-16-le", errors="replace")
    for enc in ("utf-8", "cp1251"):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            continue
    return data.decode("latin-1")


def printable(data: bytes) -> str:
    """Текст для чтения: переводы строк и табуляция остаются, остальные управляющие символы видны как <0x>."""
    return printable_text(decode(data))


def printable_text(text: str) -> str:
    out = []
    for ch in text:
        if ch in "\n\t":
            out.append(ch)
        elif ch == "\r":
            out.append("<0D>")
        elif ord(ch) < 32 or ord(ch) == 127:
            out.append(f"<{ord(ch):02X}>")
        else:
            out.append(ch)
    return "".join(out)


def log_files(log_dir: Path, port: int, day: str) -> tuple[Path, Path]:
    return Path(log_dir) / f"{day}-port{port}.raw", Path(log_dir) / f"{day}-port{port}.log"


def local_now() -> datetime:
    """Текущее время по часовому поясу сайта (Минск): счётчики обнуляются в полночь по местному времени."""
    from django.utils import timezone

    return timezone.localtime().replace(tzinfo=None)


def read_status(log_dir: Path, today: str | None = None) -> dict:
    """Состояние портов. С today: счётчики и время пакета прошлых дней не показываются (обнуление в 0:00),
    а признак «на связи» сохраняется, пока соединение открыто."""
    try:
        status = json.loads((Path(log_dir) / "status.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    if today is None:
        return status
    for item in status.values():
        if item.get("day") != today:
            item.update(bytes=0, packets=0)
            item.pop("last_at", None)
    return status


def tail(log_dir: Path, port: int, day: str, chars: int = 3000) -> str:
    _, log = log_files(log_dir, port, day)
    try:
        text = log.read_text(encoding="utf-8")
    except OSError:
        return ""
    return text[-chars:]


class Recorder:
    """Пишет пакеты в файлы и ведёт status.json: когда и откуда пришло последнее, сколько байт и пакетов."""

    def __init__(self, log_dir: Path):
        self.log_dir = Path(log_dir)
        self.log_dir.mkdir(parents=True, exist_ok=True)
        self.status_file = self.log_dir / "status.json"
        self.status = read_status(self.log_dir)
        # UTF-16 приходит кусками: нечётный хвостовой байт ждёт следующего куска того же соединения
        self._utf16: dict[tuple[int, str], bool] = {}
        self._carry: dict[tuple[int, str], bytes] = {}

    def _text(self, port: int, peer: str, data: bytes) -> str:
        key = (port, peer)
        if key not in self._utf16:
            self._utf16[key] = looks_utf16(data)
        if not self._utf16[key]:
            return printable(data)
        data = self._carry.pop(key, b"") + data
        if len(data) % 2:
            data, self._carry[key] = data[:-1], data[-1:]
        return printable_text(data.decode("utf-16-le", errors="replace"))

    def _item(self, port: int, peer: str, now: datetime) -> dict:
        item = self.status.setdefault(str(port), {"bytes": 0, "packets": 0})
        day = now.strftime("%Y-%m-%d")
        if item.get("day") != day:                       # новый день: счётчики с нуля
            item.update(bytes=0, packets=0, day=day)
            item.pop("last_at", None)
        item.update(peer=peer, label=port_map.describe(port))
        return item

    def record(self, port: int, peer: str, data: bytes, now: datetime | None = None) -> None:
        now = now or local_now()
        raw, log = log_files(self.log_dir, port, now.strftime("%Y-%m-%d"))
        with open(raw, "ab") as f:
            f.write(data)
        stamp = now.strftime("%H:%M:%S.%f")[:-3]
        with open(log, "a", encoding="utf-8") as f:
            f.write(f"\n[{stamp}] {peer} +{len(data)} байт\n{self._text(port, peer, data)}\n")
        item = self._item(port, peer, now)
        item["last_at"] = now.isoformat(timespec="seconds")
        item["bytes"] += len(data)
        item["packets"] += 1
        self.save()

    def connection(self, port: int, peer: str, opened: bool, now: datetime | None = None) -> None:
        now = now or local_now()
        item = self._item(port, peer, now)
        item["connected"] = opened
        item["changed_at"] = now.isoformat(timespec="seconds")
        self.save()

    def save(self) -> None:
        tmp = self.status_file.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.status, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(self.status_file)


async def serve(port_list: list[int], host: str, recorder: Recorder, stop: asyncio.Event,
                started: asyncio.Event | None = None, log=print, on_data=None, on_close=None) -> None:
    """Слушает порты, пока не выставлен stop. Каждое соединение читается отдельно."""

    def handler_for(port: int):
        async def handle(reader: asyncio.StreamReader, writer: asyncio.StreamWriter):
            addr = writer.get_extra_info("peername")
            peer = f"{addr[0]}:{addr[1]}" if addr else "?"
            recorder.connection(port, peer, True)
            log(f"порт {port} ({port_map.describe(port)}): подключился {peer}")
            try:
                while data := await reader.read(65536):
                    recorder.record(port, peer, data)
                    log(f"порт {port}: {peer} +{len(data)} байт")
                    if on_data:
                        try:
                            await asyncio.to_thread(on_data, port, peer, data)
                        except Exception as exc:  # приём не должен падать из-за ошибки разбора или базы
                            log(f"порт {port}: ошибка разбора: {exc!r}")
            except ConnectionError:
                pass
            finally:
                recorder.connection(port, peer, False)
                if on_close:
                    on_close(port, peer)
                log(f"порт {port}: {peer} отключился")
                writer.close()
        return handle

    servers = [await asyncio.start_server(handler_for(p), host, p) for p in port_list]
    log("Приёмник Lynx слушает порты: " + ", ".join(str(p) for p in port_list))
    if started:
        started.set()
    try:
        await stop.wait()
    finally:
        for s in servers:
            s.close()
            await s.wait_closed()
