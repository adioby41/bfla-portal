"""Очки WA к личным рекордам — только там, где таблица WA подходит к результату.

Таблицы WA есть лишь для взрослых стандартов: барьеры взрослой высоты, метания взрослым снарядом. Поэтому:
- бег и ходьба — по таблице вида (если она есть), ручной хронометраж с поправкой WA;
- прыжки — всегда;
- барьеры и стипль-чез — только если по возрасту на дату результата высота взрослая;
- метания — только взрослым снарядом (нет пометки снаряда и по возрасту вес взрослый);
- многоборья (десятиборье, семиборье, пятиборье и семиборье в помещении) — только у взрослых;
- попутный ветер больше +2,0 — без очков."""

from __future__ import annotations

import re

from apps.scoring.services import wa

from .protocol_results import implement_note

STEEPLE_ADULT_AGE = {"M": 18, "F": 18}   # юноши бегут 2000 м с/п с другой высотой и числом ям; с U20 — как взрослые


def _manual(result: str, code: str) -> bool:
    """Ручной хронометраж: десятые доли у спринта (11.2, 49.8)."""
    base = code.removesuffix("-sh")
    if base not in wa.ADD_024 and base not in wa.ADD_014:
        return False
    return bool(re.fullmatch(r"(?:\d+:)?\d{1,2}\.\d", result.strip()))


def best_points(best, athlete) -> int | None:
    """Очки WA за ЛР/СБ или None, если таблица к этому результату не подходит."""
    d = best.discipline
    code, sex = d.code, athlete.sex
    if best.value is None or not wa.has_table(sex, code):
        return None
    if getattr(best, "wind_assisted", False):
        return None
    group = d.group
    if group in ("hurdles", "throw"):
        if best.implement:
            return None
        if implement_note(code, sex, athlete.birth_date, best.date):
            return None                       # по возрасту на дату результата — юношеские барьеры или снаряд
    if group == "steeple" and best.date.year - athlete.birth_date.year < STEEPLE_ADULT_AGE.get(sex, 18):
        return None
    if group == "relay":
        return None
    # многоборья: у юношей и юниоров (мужчины до 20 лет) и девушек (до 18) другие снаряды и барьеры
    if group == "combined" and best.date.year - athlete.birth_date.year < (20 if sex == "M" else 18):
        return None
    pts = wa.points(sex, code, best.value, manual=_manual(best.result, code))
    return pts or None
