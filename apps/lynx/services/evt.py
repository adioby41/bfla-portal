"""Файл lynx.evt для FinishLynx и FieldLynx в формате eTiming (сверено с чемпионатом РБ 2026).

Строка забега:   148,3,1,Бег 10000,21.07.2026 20.00,,,,,67,148-3-1,,,,,,,,
Спортсмен:       ,406,1,Шайтор,Владислав,Витебская,,,,,,,04.10.2000,,,,,
Сектор:          58,3,1,Метание молота Девушки,HT1,1,18.07.2026 09.35,,,,,,
                 (у eTiming было «#L66 Метание молота Девушки,HT1,1,…», см. heat_line)
Эстафета:        ,72,4,Беларусь 1,,Беларусь,,,,,,,,,,,,

Круг: 1 забеги или квалификация, 3 финал. Кодировка UTF-8 без BOM, строки через LF.
"""

from dataclasses import dataclass, field
from datetime import date, datetime

ROUND_HEATS = 1
ROUND_FINAL = 3

# Префикс FieldLynx: L горизонтальные прыжки и метания, H высота и шест
FIELD_PREFIX = {"jump_h": "L", "throw": "L", "jump_v": "H"}


@dataclass
class EvtAthlete:
    bib: int | None
    position: int  # дорожка или порядковый номер
    last_name: str
    first_name: str
    affiliation: str
    birth_date: date | None = None


@dataclass
class EvtRelayTeam:
    bib: int | None
    lane: int
    name: str  # «Беларусь 1»
    affiliation: str


@dataclass
class EvtHeat:
    event_number: int
    round: int
    heat: int
    name: str
    start: datetime | None
    competition_id: int
    athletes: list[EvtAthlete | EvtRelayTeam] = field(default_factory=list)
    # Для технических видов: префикс L/H и код вида без потока (LJ, HJ, SP…)
    field_prefix: str = ""
    field_code: str = ""


def _clean(value) -> str:
    """Запятая ломает CSV без кавычек: в именах и названиях её заменяем пробелом."""
    return "" if value is None else " ".join(str(value).replace(",", " ").split())


def _dt(value: datetime | None) -> str:
    return value.strftime("%d.%m.%Y %H.%M") if value else ""


def _bib(value) -> str:
    return "" if value is None else str(value)


def heat_line(heat: EvtHeat, etiming: bool = False) -> str:
    """Строка сектора: название вида как есть и код вида с потоком (LJ1, HJ1: по коду понятно, длина это или
    высота). Приставка «#L66»/«#H66» перед названием нужна была только eTiming (Дима, 14.12.2026), результаты
    портал привязывает по номеру вида и нагрудному номеру.
    etiming=True — прежняя строка eTiming «#L66 …,LJ1,1,…» на случай, если FieldLynx без неё не откроет вид."""
    if heat.field_prefix:
        prefix = f"#{heat.field_prefix}{heat.competition_id} " if etiming else ""
        name = f"{prefix}{_clean(heat.name)}"
        code = f"{heat.field_code}{heat.heat}"
        cells = [heat.event_number, heat.round, heat.heat, name, code, heat.heat, _dt(heat.start)] + [""] * 6
    else:
        key = f"{heat.event_number}-{heat.round}-{heat.heat}"
        cells = [heat.event_number, heat.round, heat.heat, _clean(heat.name), _dt(heat.start), "", "", "", "",
                 heat.competition_id, key] + [""] * 8
    return ",".join(str(c) for c in cells)


def athlete_line(item: EvtAthlete | EvtRelayTeam) -> str:
    if isinstance(item, EvtRelayTeam):
        cells = ["", _bib(item.bib), item.lane, _clean(item.name), "", _clean(item.affiliation)] + [""] * 12
    else:
        dob = item.birth_date.strftime("%d.%m.%Y") if item.birth_date else ""
        cells = ["", _bib(item.bib), item.position, _clean(item.last_name), _clean(item.first_name),
                 _clean(item.affiliation)] + [""] * 6 + [dob] + [""] * 5
    return ",".join(str(c) for c in cells)


def render_evt(heats: list[EvtHeat], etiming: bool = False) -> str:
    lines = []
    for heat in heats:
        lines.append(heat_line(heat, etiming))
        lines.extend(athlete_line(a) for a in heat.athletes)
    return "\n".join(lines)


# --- разбор: стартовые протоколы из Lynx (lynx.evt) ------------------------------------------------------------

import re  # noqa: E402

ENCODINGS = ("utf-16", "utf-8-sig", "cp1251")


@dataclass
class ParsedHeat:
    event_number: int
    round: int
    heat: int
    name: str
    start: datetime | None
    athletes: list[EvtAthlete] = field(default_factory=list)
    is_field: bool = False


def decode(content: bytes) -> str:
    """Lynx пишет файл в UTF-16 с меткой, eTiming в UTF-8, старые файлы бывают в cp1251."""
    if content[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return content.decode("utf-16")
    for encoding in ("utf-8-sig", "cp1251"):
        try:
            return content.decode(encoding)
        except UnicodeDecodeError:
            continue
    return content.decode("utf-8", errors="replace")


def _parse_dt(text: str) -> datetime | None:
    for fmt in ("%d.%m.%Y %H.%M", "%d.%m.%Y %H:%M"):
        try:
            return datetime.strptime(text.strip(), fmt)
        except ValueError:
            continue
    return None


def _parse_date(text: str) -> date | None:
    try:
        return datetime.strptime(text.strip(), "%d.%m.%Y").date()
    except ValueError:
        return None


def _int(text: str) -> int | None:
    text = (text or "").strip()
    return int(text) if text.isdecimal() else None


FIELD_NAME = re.compile(r"^#[LH]\d*\s*")
FIELD_CODE = re.compile(r"^[A-Z]{2}\d+$")         # LJ1, HJ1, SP1: код вида и поток в 5-й колонке строки сектора


def parse_evt(text: str) -> list[ParsedHeat]:
    """Строки забегов и спортсменов (формат выше). Эстафеты и строки без номера вида пропускаются."""
    heats: list[ParsedHeat] = []
    current: ParsedHeat | None = None
    for raw in text.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        cells = [c.strip().strip('"') for c in raw.split(",")]
        if not any(cells):
            continue
        if cells[0]:
            number = _int(cells[0])
            if number is None or len(cells) < 4:
                current = None
                continue
            name = cells[3]
            is_field = name.startswith("#") or (len(cells) > 4 and bool(FIELD_CODE.match(cells[4])))
            start = _parse_dt(cells[6] if is_field and len(cells) > 6 else cells[4] if len(cells) > 4 else "")
            current = ParsedHeat(number, _int(cells[1]) or ROUND_FINAL, _int(cells[2]) or 1,
                                 FIELD_NAME.sub("", name).strip(), start, is_field=is_field)
            heats.append(current)
            continue
        if current is None or len(cells) < 4:
            continue
        last, first = cells[3], cells[4] if len(cells) > 4 else ""
        if not last:
            continue
        birth = _parse_date(cells[12]) if len(cells) > 12 else None
        current.athletes.append(EvtAthlete(bib=_int(cells[1]), position=_int(cells[2]) or 0, last_name=last,
                                           first_name=first, affiliation=cells[5] if len(cells) > 5 else "",
                                           birth_date=birth))
    return heats
