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
    if group == "steeple" and best.date.year - athlete.birth_date.year < STEEPLE_ADULT_AGE.get(sex, 18):
        return None
    if group == "relay":
        return None
    # многоборья: у юношей и юниоров (мужчины до 20 лет) и девушек (до 18) другие снаряды и барьеры
    if group == "combined" and best.date.year - athlete.birth_date.year < (20 if sex == "M" else 18):
        return None
    pts = wa.points(sex, code, best.value, manual=_manual(best.result, code))
    return pts or None


MAIN_GAP = 100      # виды, отстающие от лучшего меньше чем на столько очков, тоже основные
MAIN_MAX = 3


def main_disciplines(athlete, pbs=None) -> list:
    """Основные виды (до 3): самые частые виды за последние 2 года выступлений, при равенстве — по очкам WA.
    Без результатов в протоколах — по очкам WA (лучший и близкие к нему). Зал и стадион — один вид, показывается
    стадионный. Пустой список — данных нет (основной вид не меняется)."""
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
    starts = recent_starts(athlete)
    if starts:
        # что спортсмен реально делает: самые частые виды за последние 2 года; очки WA — только при равном
        # числе стартов (у детских снарядов очков нет, а случайный прыжок в длину с очками не должен быть основным)
        most = max(starts.values())
        core = [b for b, n in starts.items() if n >= max(ACTIVE_MIN, ACTIVE_SHARE * most)] or [
            b for b, n in starts.items() if n == most]
        core.sort(key=lambda b: (-starts[b], -best.get(b, (0, None))[0]))
        names = {d.code: d for d in Discipline.objects.filter(code__in=core)}
        chosen = [(b, best[b][1] if b in best else names.get(b)) for b in core]
        chosen = [(b, d) for b, d in chosen if d is not None]
    else:
        ranked = sorted(best.items(), key=lambda kv: -kv[1][0])
        chosen = []
        if ranked:
            top = ranked[0][1][0]
            chosen = [(base, d) for base, (pts, d) in ranked if pts > top - MAIN_GAP]
    chosen = chosen[:MAIN_MAX]
    if not chosen:
        return []
    outdoor = {d.code: d for d in Discipline.objects.filter(code__in=[b for b, _ in chosen])}
    return [outdoor.get(base, d) for base, d in chosen]


ACTIVE_MIN = 2            # стартов в виде, чтобы он был основным
ACTIVE_SHARE = 0.4        # и не меньше этой доли от самого частого вида
ACTIVE_YEARS = 2


def recent_starts(athlete) -> dict[str, int]:
    """Число дней со стартами по видам (зал и стадион вместе, без эстафет) за последние 2 года выступлений."""
    from datetime import timedelta

    rows = list(athlete.protocol_results.exclude(discipline__group="relay").values_list("discipline__code", "date"))
    if not rows:
        return {}
    since = max(d for _, d in rows) - timedelta(days=365 * ACTIVE_YEARS)
    days: dict[str, set] = {}
    for code, d in rows:
        if d >= since:
            days.setdefault(code.removesuffix("-sh"), set()).add(d)      # забег и финал в один день — один старт
    return {b: len(v) for b, v in days.items()}


def update_main_disciplines(athletes) -> dict:
    """Проставить основные виды по очкам WA."""
    from collections import Counter

    stats = Counter()
    for athlete in athletes:
        current = list(athlete.main_disciplines.all())
        new = main_disciplines(athlete)
        if not new:
            stats["нет очков WA: без изменений"] += 1
            continue
        if {d.pk for d in new} == {d.pk for d in current}:
            stats["уже так"] += 1
            continue
        athlete.main_disciplines.set(new)
        stats[f"основных видов: {len(new)}"] += 1
    return stats
