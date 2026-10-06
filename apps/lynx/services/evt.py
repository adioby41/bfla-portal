"""Файл lynx.evt для FinishLynx и FieldLynx в формате eTiming (сверено с чемпионатом РБ 2026).

Строка забега:   148,3,1,Бег 10000,21.07.2026 20.00,,,,,67,148-3-1,,,,,,,,
Спортсмен:       ,406,1,Шайтор,Владислав,Витебская,,,,,,,04.10.2000,,,,,
Сектор:          58,3,1,#L66 Метание молота Девушки,HT1,1,18.07.2026 09.35,,,,,,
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


def heat_line(heat: EvtHeat) -> str:
    if heat.field_prefix:
        name = f"#{heat.field_prefix}{heat.competition_id} {_clean(heat.name)}"
        cells = [heat.event_number, heat.round, heat.heat, name, f"{heat.field_code}{heat.heat}", heat.heat,
                 _dt(heat.start)] + [""] * 6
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


def render_evt(heats: list[EvtHeat]) -> str:
    lines = []
    for heat in heats:
        lines.append(heat_line(heat))
        lines.extend(athlete_line(a) for a in heat.athletes)
    return "\n".join(lines)
