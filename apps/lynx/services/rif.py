"""Реакция ReacTime: файл или поток RIF (Reaction Information File).

Текст как у lynx.evt: строка забега «вид, круг, забег, название», затем строки спортсменов
«, номер, дорожка, фамилия, имя, команда, реакция,». Кодировка UTF-16 с меткой или однобайтовая.
Реакция меньше 0,100 с это фальстарт по правилам World Athletics."""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation

from apps.competitions.models import Competition
from apps.protocols.models import Heat, HeatEntry

FALSE_START_BELOW = Decimal("0.100")


@dataclass
class RifRow:
    bib: int | None
    lane: int | None
    last_name: str
    first_name: str
    team: str
    reaction: Decimal | None


@dataclass
class RifHeat:
    event: int
    round: int
    heat: int
    name: str
    rows: list[RifRow] = field(default_factory=list)


def decode(data: bytes) -> str:
    if data[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return data.decode("utf-16", errors="replace")
    if data[:3] == b"\xef\xbb\xbf":
        return data.decode("utf-8-sig", errors="replace")
    if len(data) >= 4 and data[1:2] == b"\x00" and data[3:4] == b"\x00":
        return data.decode("utf-16-le", errors="replace")
    for enc in ("utf-8", "cp1251"):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            continue
    return data.decode("latin-1")


def _int(text: str) -> int | None:
    text = text.strip()
    return int(text) if text.isdigit() else None


def _decimal(text: str) -> Decimal | None:
    try:
        value = Decimal(text.strip().replace(",", "."))
    except InvalidOperation:
        return None
    return value if value > 0 else None


def parse_rif(content: bytes | str) -> list[RifHeat]:
    text = decode(content) if isinstance(content, bytes) else content
    heats: list[RifHeat] = []
    for line in text.replace("﻿", "").splitlines():
        if not line.strip() or line.startswith(";"):
            continue
        cells = line.split(",")
        if line.startswith(","):
            if not heats or len(cells) < 7:
                continue
            heats[-1].rows.append(RifRow(bib=_int(cells[1]), lane=_int(cells[2]), last_name=cells[3].strip(),
                                         first_name=cells[4].strip(), team=cells[5].strip(),
                                         reaction=_decimal(cells[6])))
        elif len(cells) >= 4 and all(_int(c) is not None for c in cells[:3]):
            heats.append(RifHeat(int(cells[0]), int(cells[1]), int(cells[2]), ",".join(cells[3:]).strip()))
    return heats


def is_false_start(reaction: Decimal | None) -> bool:
    return reaction is not None and reaction < FALSE_START_BELOW


@dataclass
class RifReport:
    name: str
    applied: int = 0
    false_starts: int = 0
    errors: list[str] = field(default_factory=list)


def apply_rif(competition: Competition, name: str, content: bytes | str) -> RifReport:
    """Реакции из RIF в забеги: забег по (вид Lynx, круг, номер), спортсмен по нагрудному номеру, иначе по дорожке."""
    report = RifReport(name)
    heats = parse_rif(content)
    if not heats:
        report.errors.append("в файле нет забегов")
        return report
    for rif in heats:
        heat = Heat.objects.filter(event__competition=competition, event__lynx_number=rif.event, round=rif.round,
                                   number=rif.heat).first()
        if heat is None:
            report.errors.append(f"нет забега: вид {rif.event}, круг {rif.round}, забег {rif.heat}")
            continue
        entries = list(HeatEntry.objects.filter(heat=heat).select_related("entry_row"))
        by_bib = {e.entry_row.bib: e for e in entries if e.entry_row.bib}
        by_lane = {e.position: e for e in entries}
        for row in rif.rows:
            entry = by_bib.get(row.bib) or by_lane.get(row.lane)
            if entry is None:
                report.errors.append(f"№ {row.bib} {row.last_name}: нет в забеге")
                continue
            if row.reaction is None:
                continue
            entry.reaction = row.reaction
            entry.save(update_fields=["reaction"])
            report.applied += 1
            report.false_starts += is_false_start(row.reaction)
    return report


class RifStream:
    """Поток RIF по сети: ReacTime шлёт текст кусками. Отдаёт пришедшие полные строки и держит у себя только
    неполную строку и последнюю строку забега (к ней относятся следующие строки спортсменов), поэтому за день
    ничего не копится (раньше буфер рос весь день и разбирался с начала при каждом куске)."""

    def __init__(self) -> None:
        self.data = b""          # неполная строка (байты)
        self.header = ""         # последняя строка забега «вид, круг, забег, название»
        self._utf16: str | None = None   # "utf-16-le"/"utf-16-be" или "" (однобайтовая/UTF-8), None: ещё не ясно

    def _lines(self, raw: bytes) -> str:
        if self._utf16:
            return raw.decode(self._utf16, errors="replace")
        return decode(raw)

    def feed(self, chunk: bytes) -> str:
        """Добавляет кусок и возвращает пришедшие полные строки текстом (неполную строку ждёт).
        Если первая из них строка спортсмена, впереди ставится строка её забега из прошлых кусков."""
        data = self.data + chunk
        if self._utf16 is None and data:
            if data[:2] in (b"\xff\xfe", b"\xfe\xff"):
                self._utf16 = "utf-16-le" if data[:2] == b"\xff\xfe" else "utf-16-be"
                data = data[2:]
            elif len(data) >= 4 and data[1:2] == b"\x00" and data[3:4] == b"\x00":
                self._utf16 = "utf-16-le"
            elif len(data) >= 4 or b"\n" in data:
                self._utf16 = ""
            else:
                self.data = data
                return ""
        if self._utf16:
            nl = "\n".encode(self._utf16)
            cut = -1
            for pos in range(len(data) - 2, -1, -2):          # перевод строки с чётного байта
                if data[pos:pos + 2] in (nl, "\r".encode(self._utf16)):
                    cut = pos + 2
                    break
        else:
            cut = max(data.rfind(b"\n"), data.rfind(b"\r")) + 1
        if cut <= 0:
            self.data = data
            return ""
        self.data = data[cut:]
        lines = [l for l in self._lines(data[:cut]).replace("\ufeff", "").splitlines() if l.strip()]
        if not lines:
            return ""
        if lines[0].startswith(",") and self.header:
            lines.insert(0, self.header)
        for line in reversed(lines):
            if not line.startswith((",", ";")):
                self.header = line
                break
        return "\n".join(lines) + "\n"
