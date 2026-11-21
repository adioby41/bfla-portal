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


MAIN_GAP = 50       # виды, отстающие от лучшего не больше чем на столько очков, тоже основные
MAIN_MAX = 3


def main_disciplines(athlete, pbs=None) -> list:
    """Основные виды по лучшим очкам WA: лучший вид и близкие к нему (до 3). Зал и стадион — один вид, показывается
    стадионный. Пустой список — очков нет (основной вид не меняется)."""
    from apps.competitions.models import Discipline

    pbs = list(pbs if pbs is not None else athlete.personalbests.select_related("discipline"))
    best: dict[str, tuple[int, object]] = {}
    for pb in pbs:
        pts = best_points(pb, athlete)
        if not pts:
            continue
        base = pb.discipline.code.removesuffix("-sh")
        if base not in best or pts > best[base][0]:
            best[base] = (pts, pb.discipline)
    if not best:
        return []
    ranked = sorted(best.items(), key=lambda kv: -kv[1][0])
    top = ranked[0][1][0]
    chosen = [(base, d) for base, (pts, d) in ranked if pts >= top - MAIN_GAP][:MAIN_MAX]
    outdoor = {d.code: d for d in Discipline.objects.filter(code__in=[b for b, _ in chosen])}
    return [outdoor.get(base, d) for base, d in chosen]


def update_main_disciplines(athletes) -> dict:
    """Проставить основные виды по очкам WA. Многоборца без очков за многоборье не трогаем."""
    from collections import Counter

    stats = Counter()
    for athlete in athletes:
        current = list(athlete.main_disciplines.all())
        new = main_disciplines(athlete)
        if not new:
            stats["нет очков WA: без изменений"] += 1
            continue
        if any(d.group == "combined" for d in current) and not any(d.group == "combined" for d in new):
            stats["многоборец без очков за многоборье: без изменений"] += 1
            continue
        if {d.pk for d in new} == {d.pk for d in current}:
            stats["уже так"] += 1
            continue
        athlete.main_disciplines.set(new)
        stats[f"основных видов: {len(new)}"] += 1
    return stats
