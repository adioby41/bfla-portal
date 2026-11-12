"""Парсер файлов .lif (резервный канал результатов FinishLynx).

Шапка: ev,rd,ht,name,wind,...,distance(10),время старта.
Строки: место или DNF/DNS/DQ, bib, дорожка, фамилия, имя, принадлежность (код Lynx),
время с тысячными (колонка 7), реакция (колонка 10), пол M/F (колонка 13).
Файл с шапкой 0,0,0 — нулевая проверка, игнорируется."""

import csv
import io
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation

STATUSES = {"DNF", "DNS", "DQ", "DSQ", "NH", "NM"}
RU_STATUSES = {"НС": "DNS", "ВЧ": "DNS", "НФ": "DNF", "ДК": "DQ", "ДСК": "DQ", "ДИСК": "DQ", "СН": "DQ", "ФС": "DQ",
               "FS": "DQ", "SCR": "DNS"}


@dataclass
class LifRow:
    place: int | None          # None у DNF, DNS, DQ
    status: str                # "" или DNF/DNS/DQ
    bib: int | None
    lane: int | None
    last_name: str
    first_name: str
    affiliation_code: str
    time_text: str             # как в файле, с тысячными
    time: Decimal | None       # секунды
    reaction: Decimal | None
    sex: str


@dataclass
class LifFile:
    event: int
    round: int
    heat: int
    name: str
    wind: Decimal | None
    distance: int | None
    started_at: str
    rows: list[LifRow] = field(default_factory=list)


def _num(text: str) -> Decimal | None:
    text = text.strip().replace(",", ".")
    if not text:
        return None
    try:
        return Decimal(text)
    except InvalidOperation:
        return None


def _int(text: str) -> int | None:
    text = text.strip()
    return int(text) if text.isdigit() else None


def parse_time(text: str) -> Decimal | None:
    """«29:20.857» → 1760.857, «10.39» → 10.39, «1:02:03.45» → 3723.45."""
    text = text.strip().replace(",", ".")
    if not text:
        return None
    seconds = Decimal(0)
    try:
        for part in text.split(":"):
            seconds = seconds * 60 + Decimal(part)
    except InvalidOperation:
        return None
    return seconds


def parse_lif(content: str | bytes) -> LifFile | None:
    """Разбор файла. Нулевая проверка (0,0,0) и пустой файл дают None."""
    if isinstance(content, bytes):
        content = content.decode("utf-8-sig", errors="replace")
    records = [r for r in csv.reader(io.StringIO(content)) if any(c.strip() for c in r)]
    if not records:
        return None
    head = records[0] + [""] * 11
    if _int(head[0]) in (None, 0):
        return None
    result = LifFile(event=int(head[0]), round=_int(head[1]) or 1, heat=_int(head[2]) or 1, name=head[3].strip(),
                     wind=_num(head[4]), distance=_int(head[9]), started_at=head[10].strip())
    for rec in records[1:]:
        rec = rec + [""] * (13 - len(rec)) if len(rec) < 13 else rec
        first = rec[0].strip().upper()
        status = first if first in STATUSES else RU_STATUSES.get(first, "")
        place = _int(rec[0])
        bib = _int(rec[1])
        if bib is None and not rec[6].strip():
            continue  # пустая строка проверки без спортсмена
        result.rows.append(LifRow(
            place=place, status=status, bib=bib, lane=_int(rec[2]), last_name=rec[3].strip(), first_name=rec[4].strip(),
            affiliation_code=rec[5].strip(), time_text=rec[6].strip(), time=parse_time(rec[6]),
            reaction=_num(rec[9]), sex=rec[12].strip().upper()[:1]))
    return result
