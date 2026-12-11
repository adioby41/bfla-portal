"""Раздел «Ветераны»: лучшие результаты по 5-летним группам и рейтинг по абсолютному результату (WMA).

Источник — результаты в карточках (ProtocolResult): архив протоколов и утверждённые соревнования портала.
Это лучшие результаты в базе портала, а не официальные рекорды РБ среди ветеранов: их утверждает РКС.
Снаряд должен совпадать с нормой группы WMA (ветеран 60 лет толкает 5 кг; результат с 7,26 кг в группу
М60-64 не идёт). Ветер больше +2,0 не учитывается."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from django.core.cache import cache
from django.db.models import F
from django.db.models.functions import ExtractYear

from apps.scoring.services import masters as M

from ..models import ProtocolResult
from .portal_results import PREFIX, masters_note

MIN_AGE = 35
CACHE_SECONDS = 600
# В зале всегда, даже если соревнование не размечено
INDOOR_CODES = {"run-60", "hurdles-60"}


@dataclass
class VetRow:
    discipline_id: int
    discipline: str
    sort: int
    code: str
    lower: bool
    athlete_id: int
    name: str
    birth: date
    region: str
    result: str
    value: Decimal
    date: date
    competition: str
    age: int
    group: str
    group_low: int
    coef: Decimal | None
    graded: Decimal | None
    graded_text: str
    place: int = 0


def _portal_indoor_ids() -> set[int]:
    from apps.competitions.models import Competition

    return {c.pk for c in Competition.objects.only("pk", "season", "arena").select_related("arena") if c.is_indoor}


def _is_indoor(r: ProtocolResult, portal_indoor: set[int]) -> bool:
    code = r.discipline.code
    if code.endswith("-sh") or code in INDOOR_CODES:
        return True
    if r.archive_competition_id:
        return r.archive_competition.indoor
    if r.source.startswith(PREFIX):
        comp = r.source[len(PREFIX):].split(":")[0]
        return comp.isdigit() and int(comp) in portal_indoor
    return False


def rows(sex: str, indoor: bool) -> list[VetRow]:
    """Все результаты ветеранов (35+ на дату старта) со своим снарядом. Кэш на 10 минут."""
    key = f"veterans:rows:{sex}:{int(indoor)}"
    cached = cache.get(key)
    if cached is not None:
        return cached
    from apps.protocols.services.masters_doc import graded_text

    portal_indoor = _portal_indoor_ids()
    qs = (ProtocolResult.objects.filter(athlete__sex=sex, value__isnull=False, athlete__birth_date__isnull=False)
          .annotate(by=ExtractYear("athlete__birth_date"), ry=ExtractYear("date"))
          .filter(by__lte=F("ry") - MIN_AGE)
          .exclude(discipline__group__in=("relay", "combined"))
          .select_related("athlete", "athlete__region", "discipline", "archive_competition"))
    out = []
    for r in qs.iterator(chunk_size=2000):
        if r.wind_assisted or _is_indoor(r, portal_indoor) != indoor:
            continue
        a = r.athlete
        age = M.age_on(a.birth_date, r.date)
        if age is None or age < MIN_AGE:
            continue
        code = r.discipline.code
        if (r.implement or "") != masters_note(code, sex, a.birth_date, r.date, indoor):
            continue
        coef = M.factor(sex, code, age)
        lower = r.discipline.lower_is_better
        graded = M.age_graded(r.value, coef, lower, Decimal("0.01"))
        group = M.age_group(sex, age, MIN_AGE)
        out.append(VetRow(
            discipline_id=r.discipline_id, discipline=r.discipline.name, sort=r.discipline.sort_order, code=code,
            lower=lower, athlete_id=a.pk, name=f"{a.last_name} {a.first_name}", birth=a.birth_date,
            region=str(a.region or ""), result=r.result, value=r.value, date=r.date, competition=r.competition,
            age=age, group=group.label, group_low=group.low, coef=coef, graded=graded,
            graded_text=graded_text(graded, lower)))
    cache.set(key, out, CACHE_SECONDS)
    return out


def _better(a: Decimal, b: Decimal, lower: bool) -> bool:
    return a < b if lower else a > b


def best_by_group(items: list[VetRow]) -> list[dict]:
    """Вид → группы по возрасту → лучший результат (при равенстве — более ранний)."""
    best: dict[tuple, VetRow] = {}
    for r in items:
        k = (r.discipline_id, r.group_low)
        cur = best.get(k)
        if cur is None or _better(r.value, cur.value, r.lower) or (r.value == cur.value and r.date < cur.date):
            best[k] = r
    blocks: dict[int, dict] = {}
    for r in sorted(best.values(), key=lambda r: (r.sort, r.discipline, r.group_low)):
        blocks.setdefault(r.discipline_id, {"discipline": r.discipline, "rows": []})["rows"].append(r)
    return list(blocks.values())


def disciplines(items: list[VetRow]) -> list[tuple[int, str]]:
    seen = {}
    for r in sorted(items, key=lambda r: (r.sort, r.discipline)):
        if r.graded is not None:
            seen.setdefault(r.discipline_id, r.discipline)
    return list(seen.items())


def years(items: list[VetRow]) -> list[int]:
    return sorted({r.date.year for r in items}, reverse=True)


def rating(items: list[VetRow], discipline_id: int, year: int | None, limit: int = 100) -> list[VetRow]:
    """Рейтинг по абсолютному результату: лучший у каждого спортсмена за год (или за всё время)."""
    best: dict[int, VetRow] = {}
    for r in items:
        if r.discipline_id != discipline_id or r.graded is None or (year and r.date.year != year):
            continue
        cur = best.get(r.athlete_id)
        if cur is None or _better(r.graded, cur.graded, r.lower):
            best[r.athlete_id] = r
    lower = next(iter(best.values())).lower if best else True
    ranked = sorted(best.values(), key=lambda r: (r.graded if lower else -r.graded, r.date))
    out, place, prev = [], 0, None
    for i, r in enumerate(ranked[:limit], 1):
        if r.graded != prev:
            place, prev = i, r.graded
        r.place = place
        out.append(r)
    return out
