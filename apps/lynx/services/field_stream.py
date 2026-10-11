"""Поток табло FieldLynx: разбор пакетов результатов (порты 2001-2006) и таймера (порты 2021-2026).

Кадр: <01> тип <02> тело <03> <04>, текст в UTF-16LE. Тип R: результат, поля через <05>:
  статус · вид · (пусто) · номер вида · раунд · поток · код · единицы · МЕСТО · ПОПЫТКА · номер · имя · команда ·
  результат · ветер · футы.
Тип T: таймер попытки, например «1:59». После кадров идут команды Trigger для физического табло, их пропускаем.
Ветер приходит отдельным пакетом после результата, поэтому записи обновляются по ключу (вид, номер, попытка/высота).
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation

SOH, STX, ETX, EOT, ENQ = "\x01", "\x02", "\x03", "\x04", "\x05"


class StreamDecoder:
    """Собирает кадры из кусков байтов одного соединения. Кодировку определяет по первым байтам:
    UTF-16LE (FieldLynx, табло FinishLynx со скриптом ResulTV) или однобайтовая (часы FinishLynx).
    Кадр может быть разрезан посреди символа и посреди тела."""

    def __init__(self) -> None:
        self._bytes = b""
        self._text = ""
        self.encoding: str | None = None

    def _decode(self, data: bytes) -> str:
        data = self._bytes + data
        if self.encoding is None:
            if len(data) < 2:
                self._bytes = data
                return ""
            self.encoding = "utf-16-le" if data[1] == 0 else "cp1251"
        if self.encoding == "utf-16-le" and len(data) % 2:
            data, self._bytes = data[:-1], data[-1:]
        else:
            self._bytes = b""
        return data.decode(self.encoding, errors="replace")

    def feed_full(self, data: bytes) -> list[tuple[str, str]]:
        """Кадры и текст перед ними (команда вида «Command=LayoutDraw;Name=Results;…»)."""
        self._text += self._decode(data)
        frames = []
        while True:
            start = self._text.find(SOH)
            if start < 0:
                self._text = self._text[-300:]          # команда без кадра пока ждёт
                break
            end = self._text.find(EOT, start)
            if end < 0:
                self._text = self._text[max(0, start - 300):]
                break
            frames.append((self._text[:start].strip(), self._text[start + 1:end]))
            self._text = self._text[end + 1:]
        return frames

    def feed(self, data: bytes) -> list[str]:
        return [frame for _, frame in self.feed_full(data)]


@dataclass
class FieldRow:
    official: bool
    event_name: str
    event_no: int | None
    round: int | None
    flight: int | None
    place: int | None
    attempt: int | None
    bib: int | None
    name: str
    team: str
    mark: str       # как пришло: «11.11», «X», «-», «2.10 XO», пусто пока спортсмен вызван и ещё не прыгнул
    wind: str       # «+1.3», «-0.4» или пусто (NW значит ветра нет)

    @property
    def called(self) -> bool:
        """Пустой результат: спортсмен вызван на сектор, попытка ещё не записана."""
        return not self.mark


@dataclass
class TimerRow:
    text: str       # «1:59» или «59»

    @property
    def seconds(self) -> int | None:
        text = self.text.strip()
        if not text:
            return None
        try:
            if ":" in text:
                minutes, secs = text.split(":", 1)
                return int(minutes) * 60 + int(secs)
            return int(text)
        except ValueError:
            return None


def _int(text: str) -> int | None:
    text = (text or "").strip()
    return int(text) if text.isdigit() else None


def parse_frame(frame: str) -> FieldRow | TimerRow | None:
    """Кадр без <01> и <04>: «R<02>…<03>команды» или «T<02>время<03>»."""
    kind, sep, rest = frame.partition(STX)
    if not sep:
        return None
    body = rest.partition(ETX)[0]
    if kind == "T":
        return TimerRow(body.strip())
    if kind != "R":
        return None
    f = [x.strip() for x in body.split(ENQ)]
    f += [""] * (16 - len(f))
    wind = f[14] if f[14].upper() != "NW" else ""
    return FieldRow(official=f[0].upper() == "OFFICIAL", event_name=f[1], event_no=_int(f[3]), round=_int(f[4]),
                    flight=_int(f[5]), place=_int(f[8]), attempt=_int(f[9]), bib=_int(f[10]), name=f[11], team=f[12],
                    mark=f[13], wind=wind)


# --- смысл поля результата ------------------------------------------------------------------

HEIGHT_CELL = re.compile(r"^(\d+[.,]\d+)(?:\s+([XO\-]+))?$")


def split_height(mark: str) -> tuple[Decimal | None, str]:
    """«2.10 XO» → (2.10, «XO»); «2.25» → (2.25, «») пока на высоте ещё нет попыток."""
    m = HEIGHT_CELL.match((mark or "").strip())
    if not m:
        return None, ""
    return Decimal(m.group(1).replace(",", ".")), m.group(2) or ""


def horizontal_mark(mark: str) -> tuple[Decimal | None, str]:
    """Метание и горизонтальные прыжки: («11.11» → (11.11, «»)), X → (None, «X»), «-» → (None, «-»)."""
    mark = (mark or "").strip()
    if mark in ("X", "x", "-", "r", "NM", "DNS"):
        return None, mark.upper() if mark != "-" else "-"
    try:
        return Decimal(mark.replace(",", ".")), ""
    except InvalidOperation:
        return None, mark


def parse_wind(text: str) -> Decimal | None:
    try:
        return Decimal((text or "").replace(",", ".")) if text else None
    except InvalidOperation:
        return None
