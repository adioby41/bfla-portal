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
CACHE_SECONDS = 6 * 3600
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


def _is_indoor(code: str, archive_indoor: bool | None, source: str, portal_indoor: set[int]) -> bool:
    if code.endswith("-sh") or code in INDOOR_CODES:
        return True
    if archive_indoor is not None:
        return archive_indoor
    if source.startswith(PREFIX):
        comp = source[len(PREFIX):].split(":")[0]
        return comp.isdigit() and int(comp) in portal_indoor
    return False


def _key(sex: str, indoor: bool) -> str:
    """Ключ кэша зависит от версии данных аналитики: она меняется ночью и после загрузки протоколов."""
    from apps.analytics.services import _version

    return f"veterans:rows:v2:{_version()}:{sex}:{int(indoor)}"


def forget() -> None:
    """Сбросить кэш раздела (новые результаты в карточках, например утверждён чемпионат ветеранов)."""
    cache.delete_many([_key(sex, indoor) for sex in ("M", "F") for indoor in (True, False)])


def _compute(sex: str) -> dict[bool, list[VetRow]]:
    """Один проход по результатам пола: и зал, и стадион. Строки берутся кортежами (values_list), без объектов
    моделей: на 400 тыс. результатов объекты ORM занимали больше половины времени страницы."""
    from apps.competitions.models import Discipline
    from apps.protocols.services.masters_doc import graded_text

    portal_indoor = _portal_indoor_ids()
    qs = (ProtocolResult.objects.filter(athlete__sex=sex, value__isnull=False, athlete__birth_date__isnull=False)
          .annotate(by=ExtractYear("athlete__birth_date"), ry=ExtractYear("date"))
          .filter(by__lte=F("ry") - MIN_AGE)
          .exclude(discipline__group__in=("relay", "combined"))
          .exclude(wind__gt=2)
          .values_list("discipline_id", "discipline__name", "discipline__sort_order", "discipline__code",
                       "discipline__unit", "athlete_id", "athlete__last_name", "athlete__first_name",
                       "athlete__birth_date", "athlete__region__name", "result", "value", "date", "competition",
                       "implement", "source", "archive_competition__indoor")
          .order_by())
    out: dict[bool, list[VetRow]] = {True: [], False: []}
    notes: dict[tuple, str] = {}
    for (d_id, d_name, d_sort, code, unit, a_id, last, first, birth, region, result, value, day, competition,
         implement, source, archive_indoor) in qs.iterator(chunk_size=5000):
        age = M.age_on(birth, day)
        if age is None or age < MIN_AGE:
            continue
        lower = unit == Discipline.Unit.TIME
        indoor = _is_indoor(code, archive_indoor, source, portal_indoor)
        nk = (code, age, indoor)                  # снаряд группы зависит только от вида, возраста и зала
        note = notes.get(nk)
        if note is None:
            note = notes[nk] = masters_note(code, sex, birth, day, indoor)
        if (implement or "") != note:
            continue
        coef = M.factor(sex, code, age)
        graded = M.age_graded(value, coef, lower, Decimal("0.01"))
        group = M.age_group(sex, age, MIN_AGE)
        out[indoor].append(VetRow(
            discipline_id=d_id, discipline=d_name, sort=d_sort, code=code, lower=lower, athlete_id=a_id,
            name=f"{last} {first}", birth=birth, region=region or "", result=result, value=value, date=day,
            competition=competition, age=age, group=group.label, group_low=group.low, coef=coef, graded=graded,
            graded_text=graded_text(graded, lower)))
    return out


def rows(sex: str, indoor: bool) -> list[VetRow]:
    """Все результаты ветеранов (35+ на дату старта) со своим снарядом. Кэш общий (Redis) до новых данных
    (версия аналитики, утверждение результатов) и не дольше CACHE_SECONDS; ночью считается заранее (warm)."""
    cached = cache.get(_key(sex, indoor))
    if cached is None:
        both = _store(sex)
        cached = both[indoor]
    return cached


def _store(sex: str) -> dict[bool, list[VetRow]]:
    both = _compute(sex)
    cache.set_many({_key(sex, indoor): items for indoor, items in both.items()}, CACHE_SECONDS)
    return both


def warm() -> None:
    for sex in ("M", "F"):
        _store(sex)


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
