"""Аналитика результатов: всё считается из результатов протоколов (ProtocolResult) и карточек спортсменов.

Правила, общие для всех вкладок:
- лучший результат спортсмена в сезоне — по каждому виду одна строка на спортсмена;
- ручной хронометраж (десятые до 600 м) по умолчанию не берётся, его можно включить в лидерах сезона;
- попутный ветер больше +2,0 не берётся;
- невзрослый снаряд или барьеры — отдельная «версия» вида: в топах сравниваются только результаты с одинаковым снарядом;
- возрастная группа — по году рождения в году сезона (U14 … U23, взрослые);
- регион — текущий регион спортсмена в карточке."""

from __future__ import annotations

import re
import statistics
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

from django.core.cache import cache
from django.db.models import Count

from apps.athletes.models import Athlete, NationalRecord, ProtocolResult, is_hand_timed
from apps.athletes.services.wa_points import best_points
from apps.competitions.models import Discipline
from apps.entries.services.validation import natural_category
from apps.scoring.services import ranks

GROUPS = ["U14", "U16", "U18", "U20", "U23", "SEN"]
GROUP_LABELS = {"U14": "U14", "U16": "U16", "U18": "U18", "U20": "U20", "U23": "U23", "SEN": "Взрослые"}
RANK_ORDER = ["МСМК", "МС", "КМС", "1", "2", "3", "1юн", "2юн", "3юн"]
HIGH_RANKS = {"МСМК", "МС", "КМС"}
TOP_N = 20
CACHE_SECONDS = 600
CACHE_LONG = 3 * 24 * 3600          # итоги вкладок живут до следующего пересчёта (версия меняется ночью и после протоколов)
SCHEMA = 2                          # поднять, если поменялся вид данных вкладок: старый кеш не прочитается
VERSION_KEY = "analytics:ver"
BUILT_KEY = "analytics:built"


def group_of(birth: date, season: int) -> str:
    return natural_category(birth, season)


def _version() -> int:
    """Версия данных аналитики: меняется ночью и после загрузки протоколов (bump_version), а не от каждого результата.
    Раньше это был COUNT по всей таблице результатов на каждый показ вкладки."""
    import time

    try:
        v = cache.get(VERSION_KEY)
        if v is None:
            v = int(time.time())
            cache.add(VERSION_KEY, v, None)
            v = cache.get(VERSION_KEY) or v
        return v
    except Exception:  # noqa: BLE001
        return 0


def bump_version() -> None:
    """Новые данные: все вкладки посчитаются заново (warm_analytics считает их сразу)."""
    import time

    cache.set(VERSION_KEY, int(time.time() * 1000), None)


def built_at():
    """Когда аналитика последний раз пересчитана заранее (warm_analytics): datetime или None."""
    from datetime import datetime

    raw = cache.get(BUILT_KEY)
    return datetime.fromisoformat(raw) if raw else None


def cached(name: str):
    """Итог вкладки — в общий кэш (Redis): он маленький, а считается долго."""
    def wrap(fn):
        def inner(*args, **kwargs):
            import hashlib

            raw = f"{SCHEMA}:{_version()}:{args}:{sorted(kwargs.items())}"
            key = f"analytics:{name}:{hashlib.md5(raw.encode()).hexdigest()}"
            data = cache.get(key)
            if data is None:
                data = fn(*args, **kwargs)
                cache.set(key, data, CACHE_LONG)
            return data
        inner.__wrapped__ = fn
        return inner
    return wrap


@cached("seasons")
def _seasons() -> list[int]:
    return [d.year for d in ProtocolResult.objects.dates("date", "year", order="DESC")]


@cached("discipline_ids")
def _discipline_ids() -> list[int]:
    return list(ProtocolResult.objects.exclude(value=None).values_list("discipline_id", flat=True).distinct())


def seasons() -> list[int]:
    return _seasons()


def disciplines_with_results():
    ids = _discipline_ids()
    return list(Discipline.objects.filter(pk__in=ids).order_by("sort_order"))


@dataclass
class Best:
    """Лучший результат спортсмена в виде за сезон (с одинаковым снарядом)."""
    athlete: Athlete
    discipline: Discipline
    result: str
    value: Decimal
    date: date
    competition: str
    implement: str
    wind: Decimal | None
    group: str
    hand: bool = False
    n: int = 1
    values: list = field(default_factory=list)
    wa: int | None = None
    rank: str = ""
    pct_nr: float | None = None


def _better(lower: bool, a: Decimal, b: Decimal) -> bool:
    return a < b if lower else a > b


def season_bests(season: int, *, discipline_id: int | None = None, sex: str | None = None, group: str | None = None,
                 region_id: int | None = None, implement: str | None = None, hand: bool = False) -> list[Best]:
    """Лучшие результаты сезона: по одной строке на спортсмена, вид и снаряд.
    Результаты читаются кортежами, спортсмены и виды — один раз: на 100 тыс. строк это секунды, а не десятки."""
    qs = ProtocolResult.objects.filter(date__year=season).exclude(value=None).exclude(wind__gt=2)
    if discipline_id:
        qs = qs.filter(discipline_id=discipline_id)
    if sex:
        qs = qs.filter(athlete__sex=sex)
    if region_id:
        qs = qs.filter(athlete__region_id=region_id)
    if implement is not None:
        qs = qs.filter(implement=implement)
    disciplines = {d.pk: d for d in Discipline.objects.all()}
    groups: dict[int, str] = {}
    best: dict[tuple, list] = {}
    hand_cache: dict[tuple, bool] = {}
    for a_id, d_id, result, value, day, comp, impl, wind, birth in qs.values_list(
            "athlete_id", "discipline_id", "result", "value", "date", "competition", "implement", "wind",
            "athlete__birth_date").iterator(chunk_size=10000):
        d = disciplines[d_id]
        hk = (d_id, result)
        is_hand = hand_cache.get(hk)
        if is_hand is None:
            is_hand = hand_cache[hk] = is_hand_timed(d, result)
        if is_hand and not hand:
            continue
        g = groups.get(a_id)
        if g is None:
            g = groups[a_id] = group_of(birth, season)
        if group and g != group:
            continue
        key = (a_id, d_id, impl)
        cur = best.get(key)
        if cur is None:
            best[key] = [result, value, day, comp, wind, is_hand, [value]]
            continue
        cur[6].append(value)
        if _better(d.lower_is_better, value, cur[1]):
            cur[:6] = [result, value, day, comp, wind, is_hand]
    athletes = Athlete.objects.select_related("region", "school").in_bulk({k[0] for k in best})
    return [Best(athletes[a], disciplines[d], v[0], v[1], v[2], v[3], i, v[4], groups[a], v[5], len(v[6]), v[6])
            for (a, d, i), v in best.items()]


def national_records() -> dict[tuple[str, str], Decimal]:
    """Рекорды РБ (взрослые): {(код вида без -sh, пол): значение}."""
    out = {}
    for r in NationalRecord.objects.filter(category="RB").exclude(value=None).select_related("discipline"):
        key = (r.discipline.code.removesuffix("-sh"), r.sex)
        lower = r.discipline.lower_is_better
        if key not in out or _better(lower, r.value, out[key]):
            out[key] = r.value
    return out


def enrich(rows: list[Best], season: int) -> list[Best]:
    """Очки WA, разряд и процент от рекорда РБ."""
    records = national_records()
    for b in rows:
        d = b.discipline
        b.wa = best_points(b, b.athlete)
        key = ranks.event_key(d.code.removesuffix("-sh"), d.group, d.distance_m, d.short_track)
        # разряд: не за ручное время (у порогов для метаний свой вес по возрасту)
        b.rank = "" if b.hand else ranks.rank_for(key, b.athlete.sex, b.group, b.value, b.date)
        nr = records.get((d.code.removesuffix("-sh"), b.athlete.sex))
        if nr and b.value and not b.implement:
            b.pct_nr = round(float(nr / b.value * 100) if d.lower_is_better else float(b.value / nr * 100), 1)
    return rows


def ranked(rows: list[Best]) -> list[Best]:
    if not rows:
        return rows
    lower = rows[0].discipline.lower_is_better
    return sorted(rows, key=lambda b: (b.value if lower else -b.value, b.date))


def histogram(values: list[Decimal], lower: bool, bins: int = 12) -> dict:
    """Распределение результатов по интервалам (для гистограммы)."""
    if not values:
        return {"labels": [], "counts": []}
    lo, hi = float(min(values)), float(max(values))
    if hi == lo:
        return {"labels": [f"{lo:.2f}"], "counts": [len(values)]}
    step = (hi - lo) / bins
    counts = [0] * bins
    for v in values:
        i = min(int((float(v) - lo) / step), bins - 1)
        counts[i] += 1
    labels = [f"{lo + i * step:.2f}–{lo + (i + 1) * step:.2f}" for i in range(bins)]
    return {"labels": labels, "counts": counts}


# --- 1. Обзор и покрытие ---------------------------------------------------------------------------------------------

@cached("overview")
def overview() -> dict:
    qs = ProtocolResult.objects
    by_season = list(qs.values_list("date__year").annotate(n=Count("id"), a=Count("athlete", distinct=True),
                                                           c=Count("competition", distinct=True)).order_by("date__year"))
    months = list(qs.values_list("date__year", "date__month").annotate(n=Count("id")).order_by("date__year", "date__month"))
    regions = defaultdict(Counter)
    for region, y, m, n in (qs.values_list("athlete__region__name", "date__year", "date__month")
                            .annotate(n=Count("id"))):
        regions[region or "—"][f"{y}-{m:02d}"] = n
    month_keys = [f"{y}-{m:02d}" for y, m, _ in months]
    peak = max((n for r in regions.values() for n in r.values()), default=1)
    data = {
        "athletes": qs.values("athlete").distinct().count(),
        "results": qs.count(),
        "marks": qs.exclude(value=None).count(),
        "competitions": qs.values("competition").distinct().count(),
        "disciplines": qs.values("discipline").distinct().count(),
        "by_season": [{"season": y, "results": n, "athletes": a, "competitions": c} for y, n, a, c in by_season],
        "months": {"labels": month_keys, "counts": [n for _, _, n in months]},
        "coverage": {"months": month_keys,
                     "rows": [{"region": r, "cells": [(regions[r].get(k, 0), round(0.08 + 0.6 * regions[r].get(k, 0) / peak, 2)
                                                       if regions[r].get(k, 0) else 0) for k in month_keys]}
                              for r in sorted(regions, key=lambda r: -sum(regions[r].values()))]},
    }
    return data


# --- 2. Лидеры сезона ------------------------------------------------------------------------------------------------

@cached("leaders")
def leaders(season: int, discipline_id: int, sex: str, group: str = "", region_id: int | None = None,
            hand: bool = False, implement: str = "") -> dict:
    rows = season_bests(season, discipline_id=discipline_id, sex=sex, group=group or None, region_id=region_id,
                        implement=implement, hand=hand)
    rows = ranked(rows)
    lower = rows[0].discipline.lower_is_better if rows else True
    top = enrich(rows[:TOP_N], season)
    implements = (ProtocolResult.objects.filter(date__year=season, discipline_id=discipline_id, athlete__sex=sex)
                  .exclude(value=None).values_list("implement").annotate(n=Count("id")).order_by("-n"))
    return {"top": top, "total": len(rows), "hist": histogram([b.value for b in rows], lower),
            "implements": [(i, n) for i, n in implements]}


TOP_WA_N = 10


@cached("top_wa")
def top_wa(season: int, sex: str, per_athlete: bool = True, n: int = TOP_WA_N) -> list[dict]:
    """Топ-N результатов года по очкам WA, все виды вместе и все возрасты в одном списке (Дима, 14.12.2026).
    Очки — только там, где таблица WA подходит: взрослый снаряд и барьеры, без ручного времени и попутного ветра > +2,0
    (молот «длиннее нормы» и детские снаряды очков не получают). per_athlete — одна строка на спортсмена (лучший вид),
    иначе спортсмен может стоять в топе несколькими видами."""
    rows = [b for b in _all_bests(season, sex) if b.wa]
    rows.sort(key=lambda b: (-b.wa, b.date))
    out, seen = [], set()
    for b in rows:
        if per_athlete and b.athlete.pk in seen:
            continue
        seen.add(b.athlete.pk)
        out.append({"wa": b.wa, "athlete": b.athlete, "group": GROUP_LABELS.get(b.group, b.group),
                    "discipline": b.discipline.name, "result": b.result, "wind": b.wind, "date": b.date,
                    "competition": b.competition, "rank": b.rank})
        if len(out) >= n:
            break
    # общее место при равных очках
    for i, r in enumerate(out):
        r["place"] = out[i - 1]["place"] if i and out[i - 1]["wa"] == r["wa"] else i + 1
    return out


# --- 3. Спортсмен: прогрессия, очки по видам, место среди ровесников, сравнение -----------------------------------

def progression(athlete: Athlete, discipline_id: int) -> dict:
    rows = [r for r in athlete.protocol_results.filter(discipline_id=discipline_id).exclude(value=None)
            .select_related("discipline").order_by("date") if not is_hand_timed(r.discipline, r.result)]
    points, best = [], None
    for r in rows:
        lower, hand = r.discipline.lower_is_better, is_hand_timed(r.discipline, r.result)
        is_pb = not hand and (best is None or _better(lower, r.value, best))   # ручное время в ЛР не идёт
        if is_pb:
            best = r.value
        points.append({"x": r.date.isoformat(), "y": float(r.value), "label": r.result, "comp": r.competition,
                       "pb": is_pb, "implement": r.implement, "hand": hand})
    return {"points": points, "implements": sorted({p["implement"] for p in points if p["implement"]})}


def athlete_profile(athlete: Athlete, season: int) -> dict:
    """Очки WA по видам (ЛР) и место среди ровесников в сезоне: «входит в X% лучших»."""
    pbs = list(athlete.personalbests.select_related("discipline").order_by("discipline__sort_order"))
    wa_bars = [(p.discipline.name, best_points(p, athlete)) for p in pbs]
    group = group_of(athlete.birth_date, season)
    mine = [b for b in season_bests(season, sex=athlete.sex, group=group) if b.athlete.pk == athlete.pk]
    places = []
    for b in mine:
        rivals = ranked([x for x in season_bests(season, discipline_id=b.discipline.pk, sex=athlete.sex, group=group,
                                                 implement=b.implement)])
        pos = next((i for i, x in enumerate(rivals, 1) if x.athlete.pk == athlete.pk), None)
        if pos:
            places.append({"discipline": b.discipline.name, "result": b.result, "implement": b.implement,
                           "place": pos, "of": len(rivals), "top_pct": round(pos / len(rivals) * 100, 1)})
    return {"wa": [(n, p) for n, p in wa_bars if p], "group": group, "places": places}


def common_disciplines(a: Athlete, b: Athlete) -> list[Discipline]:
    ids_a = set(a.protocol_results.exclude(value=None).values_list("discipline_id", flat=True))
    ids_b = set(b.protocol_results.exclude(value=None).values_list("discipline_id", flat=True))
    return list(Discipline.objects.filter(pk__in=ids_a & ids_b).order_by("sort_order"))


# --- 4–5. Регионы и разряды ------------------------------------------------------------------------------------------

_MEMO: dict = {}


def _all_bests(season: int, sex: str | None = None) -> list[Best]:
    """Лучшие результаты сезона по всем видам — в памяти процесса (большой список, в Redis его не кладём)."""
    import time

    key = (season, sex, _version())
    hit = _MEMO.get(key)
    if hit and time.monotonic() - hit[0] < CACHE_SECONDS:
        return hit[1]
    rows = enrich(season_bests(season, sex=sex), season)
    _MEMO.clear()
    _MEMO[key] = (time.monotonic(), rows)
    return rows


def top_athletes(rows: list[Best], n: int = TOP_N) -> set[int]:
    """Спортсмены, попавшие в топ-N страны хотя бы в одном виде (по полу, группе и снаряду)."""
    groups = defaultdict(list)
    for b in rows:
        groups[(b.discipline.pk, b.athlete.sex, b.group, b.implement)].append(b)
    out = set()
    for items in groups.values():
        out.update(b.athlete.pk for b in ranked(items)[:n])
    return out


def athlete_rank(rows: list[Best]) -> dict[int, str]:
    """Высший разряд спортсмена в сезоне по всем видам."""
    best = {}
    for b in rows:
        if b.rank and (b.athlete.pk not in best or RANK_ORDER.index(b.rank) < RANK_ORDER.index(best[b.athlete.pk])):
            best[b.athlete.pk] = b.rank
    return best


@cached("regions")
def regions(season: int, sex: str | None = None) -> list[dict]:
    rows = _all_bests(season, sex)
    tops, rank = top_athletes(rows), athlete_rank(rows)
    by_region = defaultdict(list)
    wa_best = defaultdict(int)
    for b in rows:
        by_region[b.athlete.region.name if b.athlete.region else "—"].append(b)
        wa_best[b.athlete.pk] = max(wa_best[b.athlete.pk], b.wa or 0)
    out = []
    for name, items in by_region.items():
        athletes = {b.athlete.pk for b in items}
        best_wa = sorted((wa_best[a] for a in athletes), reverse=True)[:10]
        out.append({"region": name, "athletes": len(athletes), "top": len(athletes & tops),
                    "high": sum(1 for a in athletes if rank.get(a) in HIGH_RANKS),
                    "ms": sum(1 for a in athletes if rank.get(a) in ("МС", "МСМК")),
                    "wa10": round(statistics.mean([w for w in best_wa if w]), 0) if any(best_wa) else 0})
    return sorted(out, key=lambda r: (-r["top"], -r["high"]))


REGION_METRICS = [("top", "В топ-20"), ("high", "КМС и выше"), ("ms", "МС и выше"), ("wa10", "Очки WA, 10 лучших"),
                  ("athletes", "Спортсменов")]
REGIONS_FROM = 2009        # с этого года есть протоколы; раньше только результаты сильнейших из WA


@cached("regions_years")
def regions_by_year(sex: str | None = None) -> dict:
    """Регионы по годам: те же показатели, что и во вкладке «Регионы», за каждый сезон с 2009 года."""
    years = sorted(y for y in seasons() if y >= REGIONS_FROM)
    table = defaultdict(dict)
    for y in years:
        for r in regions(y, sex):
            table[r["region"]][y] = r
    rows = [{"region": name, **{m: [by_year.get(y, {}).get(m, 0) for y in years] for m, _ in REGION_METRICS}}
            for name, by_year in table.items() if name != "—"]
    last = len(years) - 1
    rows.sort(key=lambda r: (-r["top"][last] if years else 0, r["region"]))
    return {"years": years, "rows": rows}


@cached("ranks")
def ranks_summary(season: int, by: str = "region") -> dict:
    """Сколько спортсменов выполнили разряды: по областям, учреждениям или тренерам."""
    rows = _all_bests(season)
    rank = athlete_rank(rows)
    athletes = {b.athlete.pk: b.athlete for b in rows}
    table = defaultdict(Counter)
    if by == "coach":
        from apps.athletes.models import Coach

        links = Coach.athletes.through.objects.filter(athlete_id__in=list(rank)).values_list("athlete_id", "coach_id")
        coach_names = {c.pk: str(c) for c in Coach.objects.filter(pk__in={c for _, c in links})}
        for a, c in links:
            table[coach_names[c]][rank[a]] += 1
    else:
        for a, r in rank.items():
            athlete = athletes[a]
            name = (athlete.region.name if by == "region" else (str(athlete.school) if athlete.school_id else "")) or "—"
            table[name][r] += 1
    rows_out = [{"name": n, "counts": [c.get(r, 0) for r in RANK_ORDER], "high": sum(c.get(r, 0) for r in HIGH_RANKS),
                 "total": sum(c.values())} for n, c in table.items()]
    rows_out.sort(key=lambda r: (-r["high"], -r["total"]))
    return {"ranks": RANK_ORDER, "rows": rows_out,
            "totals": [sum(r["counts"][i] for r in rows_out) for i in range(len(RANK_ORDER))]}


@cached("ranks_years")
def ranks_by_year(region: str | None = None) -> dict:
    """Разряды по годам (с 2009): сколько спортсменов области (или всей страны) имели высший разряд сезона."""
    years = sorted(y for y in seasons() if y >= REGIONS_FROM)
    rows = []
    for y in years:
        data = ranks_summary(y, "region")
        if region:
            row = next((r for r in data["rows"] if r["name"] == region), None)
            counts = row["counts"] if row else [0] * len(RANK_ORDER)
        else:
            counts = data["totals"]
        rows.append({"year": y, "counts": counts, "high": sum(counts[:3]), "ms": sum(counts[:2]), "total": sum(counts)})
    return {"ranks": RANK_ORDER, "rows": rows}


# --- 6. Возраст и отсев ----------------------------------------------------------------------------------------------

@cached("age_pyramid")
def age_pyramid(season: int, region_id: int | None = None) -> dict:
    """Сколько спортсменов выступало в сезоне по годам рождения: мужчины и женщины."""
    qs = ProtocolResult.objects.filter(date__year=season)
    if region_id:
        qs = qs.filter(athlete__region_id=region_id)
    pairs = Counter()
    for y, s, n in (qs.values_list("athlete__birth_date__year", "athlete__sex")
                    .annotate(n=Count("athlete", distinct=True))):
        pairs[(y, s)] = n
    years = sorted({y for y, _ in pairs}, reverse=True)
    return {"years": years, "M": [pairs.get((y, "M"), 0) for y in years], "F": [pairs.get((y, "F"), 0) for y in years],
            "groups": [{"group": GROUP_LABELS[g], "M": sum(pairs.get((y, "M"), 0) for y in years if group_of(date(y, 7, 1), season) == g),
                        "F": sum(pairs.get((y, "F"), 0) for y in years if group_of(date(y, 7, 1), season) == g)}
                       for g in GROUPS]}


@cached("dropout")
def dropout(season: int) -> dict:
    """Кто выступал в прошлом сезоне и не выступил в этом: по группам (в прошлом сезоне) и областям."""
    prev = season - 1
    before = set(ProtocolResult.objects.filter(date__year=prev).values_list("athlete_id", flat=True))
    now = set(ProtocolResult.objects.filter(date__year=season).values_list("athlete_id", flat=True))
    athletes = Athlete.objects.filter(pk__in=before).select_related("region")
    by_group, by_region = defaultdict(lambda: [0, 0]), defaultdict(lambda: [0, 0])
    for a in athletes:
        gone = a.pk not in now
        g = group_of(a.birth_date, prev)
        by_group[g][0] += 1
        by_group[g][1] += gone
        r = a.region.name if a.region else "—"
        by_region[r][0] += 1
        by_region[r][1] += gone

    def rows(d, order=None):
        keys = order or sorted(d, key=lambda k: -d[k][0])
        return [{"name": GROUP_LABELS.get(k, k), "was": d[k][0], "gone": d[k][1],
                 "pct": round(d[k][1] / d[k][0] * 100, 1) if d[k][0] else 0} for k in keys if k in d]
    return {"prev": prev, "season": season, "groups": rows(by_group, GROUPS), "regions": rows(by_region),
            "was": len(before), "gone": len(before - now), "new": len(now - before)}


# --- 7. Тренеры и учреждения -----------------------------------------------------------------------------------------

def improvement(season: int) -> dict[int, float]:
    """Средний прирост лучшего результата спортсмена от прошлого сезона к этому, % (плюс — лучше)."""
    now = {(b.athlete.pk, b.discipline.pk, b.implement): b for b in _all_bests(season)}
    before = {(b.athlete.pk, b.discipline.pk, b.implement): b for b in _all_bests(season - 1)}
    per = defaultdict(list)
    for key, b in now.items():
        p = before.get(key)
        if not p or not p.value:
            continue
        change = (p.value - b.value) / p.value if b.discipline.lower_is_better else (b.value - p.value) / p.value
        per[key[0]].append(float(change) * 100)
    return {a: statistics.mean(v) for a, v in per.items()}


@cached("coaches")
def coaches_and_schools(season: int, by: str = "coach") -> list[dict]:
    rows = _all_bests(season)
    tops, rank, growth = top_athletes(rows), athlete_rank(rows), improvement(season)
    athletes = {b.athlete.pk: b.athlete for b in rows}
    members = defaultdict(set)
    if by == "coach":
        from apps.athletes.models import Coach

        for a, c in Coach.athletes.through.objects.filter(athlete_id__in=list(athletes)).values_list("athlete_id",
                                                                                                    "coach_id"):
            members[c].add(a)
        names = {c.pk: str(c) for c in Coach.objects.filter(pk__in=list(members))}
    else:
        for a in athletes.values():
            if a.school_id:
                members[a.school_id].add(a.pk)
        from apps.athletes.models import SportsSchool

        names = {s.pk: str(s) for s in SportsSchool.objects.filter(pk__in=list(members))}
    out = []
    for key, ids in members.items():
        g = [growth[a] for a in ids if a in growth]
        out.append({"pk": key, "name": names.get(key, "—"), "athletes": len(ids), "top": len(ids & tops),
                    "high": sum(1 for a in ids if rank.get(a) in HIGH_RANKS),
                    "growth": round(statistics.mean(g), 1) if g else None, "growth_n": len(g)})
    return sorted(out, key=lambda r: (-r["top"], -r["high"], -r["athletes"]))[:100]


# --- 8. Глубина вида -------------------------------------------------------------------------------------------------

@cached("depth")
def depth(season: int, sex: str, group: str = "SEN") -> list[dict]:
    rows = [b for b in _all_bests(season, sex) if b.group == group and not b.implement]
    by = defaultdict(list)
    for b in rows:
        by[b.discipline.pk].append(b)
    out = []
    for items in by.values():
        items = ranked(items)
        d = items[0].discipline
        first, eighth = items[0], items[7] if len(items) >= 8 else None
        gap = None
        if eighth:
            gap = round(float(abs(eighth.value - first.value) / first.value * 100), 1)
        out.append({"discipline": d.name, "code": d.code, "n": len(items), "first": first.result,
                    "first_name": first.athlete.full_name, "eighth": eighth.result if eighth else "",
                    "gap": gap, "k1000": sum(1 for b in items if (b.wa or 0) >= 1000),
                    "high": sum(1 for b in items if b.rank in HIGH_RANKS), "order": d.sort_order})
    return sorted(out, key=lambda r: r["order"])


# --- 9. Нормативы отбора ---------------------------------------------------------------------------------------------

@cached("standards")
def standards() -> list[dict]:
    from .models import QualifyingStandard

    out = []
    for st in QualifyingStandard.objects.select_related("discipline").order_by("name", "sex", "discipline__sort_order"):
        if st.value is None:
            continue
        lower = st.discipline.lower_is_better
        rows = [b for b in season_bests(st.season, discipline_id=st.discipline_id, sex=st.sex, group=st.group,
                                        implement="")
                if (b.value <= st.value if lower else b.value >= st.value)]
        out.append({"standard": st, "athletes": ranked(rows)})
    return out


# --- 10. Календарь формы ---------------------------------------------------------------------------------------------

@cached("calendar")
def form_calendar(season: int, group_code: str = "", age: str = "") -> dict:
    """По месяцам: сколько результатов и сколько лучших результатов сезона показано в этом месяце.
    Можно ограничить группой видов и возрастной группой."""
    rows = _all_bests(season)
    if group_code:
        rows = [b for b in rows if b.discipline.group == group_code]
    if age:
        rows = [b for b in rows if b.group == age]
    bests = Counter(b.date.month for b in rows)
    qs = ProtocolResult.objects.filter(date__year=season).exclude(value=None)
    if group_code:
        qs = qs.filter(discipline__group=group_code)
    starts = Counter()
    for month, birth in qs.values_list("date__month", "athlete__birth_date").iterator(chunk_size=10000):
        if not age or group_of(birth, season) == age:
            starts[month] += 1
    months = list(range(1, 13))
    return {"labels": ["янв", "фев", "мар", "апр", "май", "июн", "июл", "авг", "сен", "окт", "ноя", "дек"],
            "starts": [starts.get(m, 0) for m in months], "bests": [bests.get(m, 0) for m in months]}


# --- 11. Стабильность ------------------------------------------------------------------------------------------------

@cached("stability")
def stability(season: int, discipline_id: int, sex: str, group: str = "") -> list[dict]:
    """Разброс результатов спортсмена в сезоне (коэффициент вариации) среди сильнейших, у кого 3 и больше стартов."""
    rows = ranked([b for b in season_bests(season, discipline_id=discipline_id, sex=sex, group=group or None)
                   if len(b.values) >= 3])[:40]
    out = []
    for b in rows:
        vals = [float(v) for v in b.values]
        mean = statistics.mean(vals)
        cv = statistics.pstdev(vals) / mean * 100 if mean else 0
        out.append({"athlete": b.athlete, "best": b.result, "mean": round(mean, 2), "n": len(vals),
                    "cv": round(cv, 2), "implement": b.implement})
    return out


# --- 12. Качество данных ---------------------------------------------------------------------------------------------

JUMP_PCT = {"time": 5.0, "distance": 10.0, "points": 10.0}
JUMP_WINDOW_DAYS = 365


def jump_over_others(r, items, lower: bool) -> tuple[float | None, float | None]:
    """На сколько % результат лучше лучшего из остальных результатов спортсмена за ±год. Сравнение с медианой
    карьеры давало ложные аномалии у растущих юниоров: 4.50 при 4.40 и 4.30 рядом — это норма.
    Меньше двух других стартов рядом — судить не по чему (None)."""
    others = [float(o[4]) for o in items if o[0] != r[0] and abs((o[5] - r[5]).days) <= JUMP_WINDOW_DAYS]
    if len(others) < 2:
        return None, None
    v = float(r[4])
    best = min(others) if lower else max(others)
    return ((best - v) / best * 100 if lower else (v - best) / best * 100), best


def suspicious(limit: int = 300) -> list[dict]:
    """Подозрительные результаты: сильно лучше остальных результатов спортсмена в виде (при 3 и больше стартах),
    или почти рекорд РБ у не взрослого."""
    data = _suspicious_ids()
    rows = ProtocolResult.objects.select_related("athlete", "discipline").in_bulk([pk for pk, _ in data[:limit]])
    return [{"r": rows[pk], "why": why} for pk, why in data[:limit] if pk in rows]


@cached("suspicious")
def _suspicious_ids() -> list[tuple[int, str]]:
    records = national_records()
    disciplines = {d.pk: d for d in Discipline.objects.all()}
    per = defaultdict(list)
    for row in (ProtocolResult.objects.exclude(value=None)
                .values_list("pk", "athlete_id", "discipline_id", "implement", "value", "date", "athlete__sex",
                             "athlete__birth_date").iterator(chunk_size=10000)):
        per[(row[1], row[2], row[3])].append(row)
    out = []
    for (a_id, d_id, impl), items in per.items():
        d = disciplines[d_id]
        if len(items) >= 3:
            for r in items:
                diff, best = jump_over_others(r, items, d.lower_is_better)
                if diff is not None and diff > JUMP_PCT.get(d.unit, 10.0):
                    out.append((r[5], r[0], f"лучше остальных за год ({best:g}) на {diff:.0f}%"))
        nr = records.get((d.code.removesuffix("-sh"), items[0][6]))
        if nr and not impl:
            for r in items:
                age = r[5].year - r[7].year
                pct = float(nr / r[4] * 100) if d.lower_is_better else float(r[4] / nr * 100)
                if age < 18 and pct >= 97:
                    out.append((r[5], r[0], f"{pct:.0f}% от рекорда РБ в {age} лет"))
    out.sort(key=lambda x: x[0], reverse=True)
    return [(pk, why) for _, pk, why in out]


ANOMALY_MIN_AGE = 16      # U18, U20, U23 и взрослые; у детей рост результатов скачками — это норма
MASS_ANOMALY = 3          # столько спортсменов с аномалией в одном виде одного протокола — массовая (вид разобран неверно?)


def anomalies(limit: int = 300) -> dict:
    """Аномалии результатов для проверки по протоколу: точечные (один спортсмен) и массовые (вид протокола целиком).
    Только 16 лет и старше; отмеченные «всё верно» (AnomalyOk) не показываются."""
    from .models import AnomalyOk

    data = _suspicious_ids()
    why = dict(data)
    ok = set(AnomalyOk.objects.values_list("result_id", flat=True))
    rows = ProtocolResult.objects.select_related("athlete", "discipline").in_bulk([pk for pk in why if pk not in ok])
    rows = {pk: r for pk, r in rows.items() if r.date.year - r.athlete.birth_date.year >= ANOMALY_MIN_AGE}
    groups = defaultdict(list)
    for pk, r in rows.items():
        # у WA/EA «файл» один на все старты — группа по соревнованию и дате
        extra = (r.competition, r.date) if r.source in ("WA", "EA") else ("", None)
        groups[(r.source, r.discipline_id, r.event_label) + extra].append({"r": r, "why": why[pk]})
    mass, single = [], []
    for (src, _, label, *_rest), items in groups.items():
        items.sort(key=lambda x: x["r"].athlete.last_name)
        if len(items) >= MASS_ANOMALY:
            r0 = items[0]["r"]
            mass.append({"source": src, "label": label, "discipline": r0.discipline, "date": r0.date,
                         "competition": r0.competition, "rows": items, "ids": ",".join(str(x["r"].pk) for x in items)})
        else:
            single.extend(items)
    mass.sort(key=lambda g: g["date"], reverse=True)
    single.sort(key=lambda x: x["r"].date, reverse=True)
    return {"mass": mass, "single": single[:limit], "single_total": len(single)}


def mark_anomalies_ok(ids, user) -> int:
    from .models import AnomalyOk

    have = set(AnomalyOk.objects.filter(result_id__in=ids).values_list("result_id", flat=True))
    new = [AnomalyOk(result_id=i, checked_by=user) for i in set(ids) - have
           if ProtocolResult.objects.filter(pk=i).exists()]
    AnomalyOk.objects.bulk_create(new)
    return len(new)


CHAMP_PLACES = (1, 2, 3, 8)
WA_CHAMP = re.compile(r"^Belarus (Indoor )?Championships", re.I)
WA_NOT_SENIOR = re.compile(r"U\d\d|junior|youth|university|race walking|relay|combined", re.I)


def _distinct(rows: list, first) -> list:
    """Делящие одно место: сначала тот, кто уже стоит в клетке, затем остальные (один человек — один раз)."""
    out, seen = [], set()
    for r in ([first] if first else []) + list(rows):
        key = getattr(r, "athlete_id", None) or ("g", getattr(r, "last_name", "").lower(), getattr(r, "first_name", "").lower(), "" if hasattr(r, "last_name") else id(r))
        if key not in seen:
            seen.add(key)
            out.append(r)
    return out


@cached("championships")
def championships(discipline_id: int, sex: str, indoor: bool) -> dict:
    """Чемпионаты Беларуси по годам: результат 1, 2, 3 и 8 места в финале (или в виде без забегов).
    Протоколы — с 2010 года; раньше — финалы «Belarus Championships» из WA (обычно только призёры)."""
    from apps.athletes.services.national_titles import category

    d = Discipline.objects.get(pk=discipline_id)
    want = "Чемпионат Беларуси в помещении" if indoor else "Чемпионат Беларуси"
    qs = (ProtocolResult.objects.filter(discipline=d, athlete__sex=sex, round__in=["", "финал"], implement="")
          .exclude(value=None).exclude(event_label__startswith="[многоб.]").select_related("athlete"))
    finals = defaultdict(list)                  # (файл, год) -> результаты финала
    for r in qs.iterator(chunk_size=5000):
        if r.source in ("WA", "EA"):
            m = WA_CHAMP.search(r.competition or "")
            if not m or WA_NOT_SENIOR.search(r.competition) or bool(m.group(1) or "(i)" in r.competition) != indoor:
                continue
        elif category(r.competition, r.date, d) != want:
            continue
        finals[(r.source, r.competition if r.source in ("WA", "EA") else "", r.date.year)].append(r)
    by_year = defaultdict(dict)
    shared = defaultdict(lambda: defaultdict(list))   # делёж места: год -> место -> все с этим местом
    for rows in finals.values():
        if all(r.place is None for r in rows):  # в протоколе финала мест нет — по результату
            for i, r in enumerate(sorted(rows, key=lambda r: r.value if d.lower_is_better else -r.value), 1):
                r.place = i
        for r in rows:
            if r.place is None or not 1 <= r.place <= 8:
                continue
            shared[r.date.year][r.place].append(r)
            if r.place not in CHAMP_PLACES:
                continue
            cell = by_year[r.date.year].get(r.place)
            if cell is None or _better(d.lower_is_better, r.value, cell.value):
                by_year[r.date.year][r.place] = r
    # места, которых в базе нет (иностранцы на открытом чемпионате), — из протоколов: ChampionshipGuest
    from .models import ChampionshipGuest

    for gst in ChampionshipGuest.objects.filter(discipline=d, sex=sex, indoor=indoor, place__lte=8):
        gst.athlete = None
        shared[gst.year][gst.place].append(gst)
        if gst.place in CHAMP_PLACES and gst.place not in by_year[gst.year]:
            by_year[gst.year][gst.place] = gst
    # делёж (два вторых — третьего нет): пустое место занимает следующий из делящих, с тем же результатом (Дима, 09.12)
    for y, places in shared.items():
        for p in CHAMP_PLACES:
            if p in by_year[y]:
                continue
            for k in range(p - 1, 0, -1):
                same = _distinct(places.get(k, []), by_year[y].get(k))
                if len(same) >= p - k + 1:
                    by_year[y][p] = same[p - k]
                    break
                if places.get(k):
                    break
    years = sorted(by_year)
    rows = [{"year": y, "cells": [by_year[y].get(p) for p in CHAMP_PLACES]} for y in years]
    series = {p: [float(by_year[y][p].value) if p in by_year[y] and by_year[y][p].value is not None else None
                  for y in years] for p in CHAMP_PLACES}
    return {"discipline": d, "rows": rows, "years": years, "series": series, "lower": d.lower_is_better}


# --- 13. Соревнования (справочник архива) ----------------------------------------------------------------------------

@cached("competitions")
def competitions(season: int, level: str = "", indoor: str = "") -> dict:
    from apps.athletes.models import ArchiveCompetition

    qs = ArchiveCompetition.objects.filter(start_date__year=season)
    totals = {"by_level": [(ArchiveCompetition.Level(k).label, v) for k, v in
                           Counter(qs.values_list("level", flat=True)).most_common()],
              "by_city": Counter(c or "—" for c in qs.values_list("city", flat=True)).most_common(12)}
    if level:
        qs = qs.filter(level=level)
    if indoor in ("1", "0"):
        qs = qs.filter(indoor=indoor == "1")
    return {"rows": list(qs.order_by("start_date")), "totals": totals,
            "strongest": list(qs.exclude(strength=None).order_by("-strength")[:10]),
            "levels": ArchiveCompetition.Level.choices}


# --- 14. Разряды к оформлению ----------------------------------------------------------------------------------------

@cached("rank_audit")
def rank_audit(season: int, minimum: str = "КМС") -> list[dict]:
    """Кто в сезоне выполнил разряд выше, чем записан в карточке (по порогам текущих разрядных требований)."""
    limit = RANK_ORDER.index(minimum)
    best: dict[int, Best] = {}
    for b in _all_bests(season):
        if not b.rank or RANK_ORDER.index(b.rank) > limit:
            continue
        cur = best.get(b.athlete.pk)
        if cur is None or RANK_ORDER.index(b.rank) < RANK_ORDER.index(cur.rank) or (b.rank == cur.rank and (b.wa or 0) > (cur.wa or 0)):
            best[b.athlete.pk] = b
    out = []
    for b in best.values():
        have = b.athlete.rank
        if have and have in RANK_ORDER and RANK_ORDER.index(have) <= RANK_ORDER.index(b.rank):
            continue
        out.append({"athlete": b.athlete, "have": have or "—", "got": b.rank, "discipline": b.discipline.name,
                    "result": b.result, "date": b.date, "competition": b.competition, "wa": b.wa})
    return sorted(out, key=lambda r: (RANK_ORDER.index(r["got"]), -(r["wa"] or 0)))


# --- 15. Охота за рекордами ------------------------------------------------------------------------------------------

def _is_standard(record) -> bool:
    """«Исходный результат» в списке рекордов — норматив, пока рекорда нет."""
    return (record.athletes or "").strip().lower() == "исходный результат"


def _gap_text(gap, discipline) -> dict:
    """Сколько не хватает до рекорда — по-человечески: «рекорд», «лучше на 18.13», «−1:13.40», «−0.35 м»."""
    g = float(gap)
    if abs(g) < 0.005:
        return {"gap_text": "рекорд", "gap_kind": "record"}
    a = abs(g)
    if discipline.unit == "time":
        text = f"{int(a // 60)}:{a % 60:05.2f}" if a >= 60 else f"{a:.2f}"
    elif discipline.unit == "points":
        text = f"{a:.0f}"
    else:
        text = f"{a:.2f} м"
    return {"gap_text": ("лучше на " if g < 0 else "−") + text, "gap_kind": "better" if g < 0 else "short"}


@cached("record_hunt")
def record_hunt(season: int, category: str = "RB", per_record: int = 5) -> list[dict]:
    """Кто в текущем сезоне ближе всего к рекорду РБ (или возрастному рекорду)."""
    age_limit = {"U23": 22, "U20": 19, "U18": 17}.get(category)
    rows = [b for b in _all_bests(season) if not b.implement and not b.hand]      # только текущий сезон
    best: dict[tuple, Best] = {}
    for b in rows:
        if age_limit is not None and season - b.athlete.birth_date.year > age_limit:
            continue
        k = (b.athlete.pk, b.discipline.code.removesuffix("-sh") if b.discipline.code != "combined-7-sh" else b.discipline.code,
             b.discipline.short_track)
        if k not in best or _better(b.discipline.lower_is_better, b.value, best[k].value):
            best[k] = b
    by_disc = defaultdict(list)
    for (a, code, sh), b in best.items():
        by_disc[(code, b.discipline.short_track, b.athlete.sex)].append(b)
    out = []
    for r in (NationalRecord.objects.filter(category=category, variant="").exclude(value=None)
              .select_related("discipline").order_by("sex", "discipline__sort_order")):
        if not r.discipline:
            continue
        code = r.discipline.code.removesuffix("-sh") if r.discipline.code != "combined-7-sh" else r.discipline.code
        cands = by_disc.get((code, r.short_track or r.discipline.short_track, r.sex), [])
        lower = r.discipline.lower_is_better
        cands = sorted(cands, key=lambda b: b.value if lower else -b.value)[:per_record]
        if not cands:
            continue
        out.append({"record": r, "lower": lower, "standard": _is_standard(r), "rows": [
            {"b": b, "pct": round(float(r.value / b.value * 100) if lower else float(b.value / r.value * 100), 1),
             "gap": (b.value - r.value) if lower else (r.value - b.value),
             **_gap_text((b.value - r.value) if lower else (r.value - b.value), r.discipline)} for b in cands]})
    out.sort(key=lambda x: -x["rows"][0]["pct"])
    return out


# --- 16. Топ-листы за всё время --------------------------------------------------------------------------------------

@cached("all_time")
def all_time(discipline_id: int, sex: str, n: int = 50) -> list:
    """Лучший результат каждого спортсмена за всю историю базы (ЛР без облегчённых снарядов, ручного времени и попутного ветра)."""
    from apps.athletes.models import PersonalBest

    d = Discipline.objects.get(pk=discipline_id)
    qs = (PersonalBest.objects.filter(discipline=d, athlete__sex=sex, implement="").exclude(value=None)
          .select_related("athlete__region", "discipline"))
    rows = [p for p in qs if not p.hand_timed and not p.wind_assisted]
    rows.sort(key=lambda p: (p.value if d.lower_is_better else -p.value, p.date))
    for p in rows[:n]:
        p.wa = best_points(p, p.athlete)
    return rows[:n]


@cached("all_time_wa")
def all_time_wa(sex: str, n: int = 100) -> list[dict]:
    """Сильнейшие за всю историю по очкам WA: лучший вид каждого спортсмена."""
    from apps.athletes.models import PersonalBest

    best: dict[int, tuple] = {}
    for p in (PersonalBest.objects.filter(athlete__sex=sex, implement="").exclude(value=None)
              .select_related("athlete__region", "discipline").iterator(chunk_size=5000)):
        if p.hand_timed:
            continue
        pts = best_points(p, p.athlete)
        if pts and (p.athlete_id not in best or pts > best[p.athlete_id][0]):
            best[p.athlete_id] = (pts, p)
    top = sorted(best.values(), key=lambda x: -x[0])[:n]
    return [{"wa": pts, "athlete": p.athlete, "discipline": p.discipline.name, "result": p.result, "date": p.date,
             "competition": p.competition} for pts, p in top]


# --- 17–18. Юниоры во взрослых и таланты (по очкам WA сезонных лучших) ------------------------------------------------

def _sb_points() -> list[tuple]:
    """(спортсмен, сезон, возраст в сезоне, лучшие очки WA сезона) из витрины AthleteSeason."""
    from .models import AthleteSeason

    return list(AthleteSeason.objects.exclude(best_wa=None).values_list("athlete_id", "season", "age", "best_wa"))


@cached("juniors")
def juniors_to_seniors(last_season: int) -> dict:
    """Спортсмены, которым уже исполнилось 23: уровень в 16–19 лет → лучший уровень в 23+ (очки WA)."""
    youth, adult, seen_adult = defaultdict(int), defaultdict(int), set()
    for a, s, age, p in _sb_points():
        if 16 <= age <= 19:
            youth[a] = max(youth[a], p)
        elif age >= 23:
            adult[a] = max(adult[a], p)
            seen_adult.add(a)
    births = dict(Athlete.objects.filter(pk__in=list(youth)).values_list("pk", "birth_date"))
    eligible = [a for a in youth if last_season - births[a].year >= 23 and births[a].year >= 1992]
    tiers = [(1000, 9999, "1000+"), (900, 999, "900–999"), (800, 899, "800–899"), (700, 799, "700–799")]
    out = []
    for lo, hi, label in tiers:
        ids = [a for a in eligible if lo <= youth[a] <= hi]
        if not ids:
            continue
        stayed = [a for a in ids if a in seen_adult]
        out.append({"tier": label, "n": len(ids), "stayed": len(stayed), "stayed_pct": round(len(stayed) / len(ids) * 100),
                    "k1000": sum(adult[a] >= 1000 for a in stayed), "k1100": sum(adult[a] >= 1100 for a in stayed),
                    "better": sum(adult[a] > youth[a] for a in stayed),
                    "better_pct": round(sum(adult[a] > youth[a] for a in stayed) / len(stayed) * 100) if stayed else 0})
    lost = sorted((a for a in eligible if youth[a] >= 950 and a not in seen_adult), key=lambda a: -youth[a])[:30]
    athletes = Athlete.objects.select_related("region").in_bulk(lost)
    return {"tiers": out, "lost": [{"athlete": athletes[a], "youth": youth[a]} for a in lost], "n": len(eligible)}


TALENT_LEVELS = ("national", "intl")
TALENT_GROUPS = [("run", "Бег"), ("hurdles", "Барьеры и с/п"), ("jump", "Прыжки"), ("throw", "Метания"), ("walk", "Ходьба"),
                 ("combined", "Многоборья")]
GROUP_OF = {"steeple": "hurdles", "jump_h": "jump", "jump_v": "jump"}      # республиканские и международные старты (уровень из «Соревнований архива»)


@cached("talents")
def talents(season: int, max_age: int = 19, n: int | None = 50, group: str = "", min_age: int = 0) -> list[dict]:
    """Самый большой рост лучшего результата сезона в процентах к прошлому сезону — U20 и младше (до max_age лет в сезоне).
    Только республиканские и международные соревнования; тот же вид и тот же снаряд/барьеры (иначе сравнивать нельзя);
    без ручного времени, попутного ветра и аннулированных результатов. «Среди ровесников» — место результата в виде
    (с тем же снарядом) среди спортсменов того же года рождения в этом сезоне."""
    from apps.athletes.models import ArchiveCompetition
    from apps.athletes.models import is_hand_timed

    files = set()
    for srcs in ArchiveCompetition.objects.filter(level__in=TALENT_LEVELS).values_list("sources", flat=True):
        files.update(f.strip() for f in srcs.split("\n") if f.strip())
    qs = (ProtocolResult.objects.filter(date__year__in=(season, season - 1), source__in=files)
          .exclude(value=None).exclude(wind__gt=2).select_related("discipline", "athlete")
          .filter(athlete__birth_date__year__gte=season - max_age, athlete__birth_date__year__lte=season - min_age))
    best, starts = {}, Counter()                # (спортсмен, вид, снаряд, сезон) -> результат / число стартов
    for r in qs.iterator(chunk_size=5000):
        d = r.discipline
        if d.group == "relay" or is_hand_timed(d, r.result) or (group and GROUP_OF.get(d.group, d.group) != group):
            continue
        k = (r.athlete_id, d.pk, r.implement, r.date.year)
        starts[k] += 1
        if k not in best or _better(d.lower_is_better, r.value, best[k].value):
            best[k] = r
    peers = defaultdict(list)                   # (вид, снаряд, пол, год рождения) -> результаты сезона
    for (a, d, impl, y), r in best.items():
        if y == season:
            peers[(d, impl, r.athlete.sex, r.athlete.birth_date.year)].append(r.value)
    rows = {}
    for (a, d, impl, y), r in best.items():
        if y != season or (a, d, impl, season - 1) not in best or starts[(a, d, impl, season - 1)] < 2:
            continue                            # прошлый сезон из одного старта — случайный, не сравниваем
        old = best[(a, d, impl, season - 1)]
        lower = r.discipline.lower_is_better
        pct = float((old.value - r.value) / old.value * 100) if lower else float((r.value - old.value) / old.value * 100)
        if pct <= 0 or (a in rows and rows[a]["pct"] >= pct):
            continue
        group = sorted(peers[(d, impl, r.athlete.sex, r.athlete.birth_date.year)], reverse=not lower)
        rows[a] = {"athlete": r.athlete, "age": season - r.athlete.birth_date.year, "discipline": r.discipline.name,
                   "implement": impl, "prev": old.result, "now": r.result, "pct": round(pct, 1),
                   "prev_comp": old.competition, "now_comp": r.competition,
                   "peer_rank": group.index(r.value) + 1, "peers": len(group)}
    out = sorted(rows.values(), key=lambda x: -x["pct"])[:n]
    ids = [x["athlete"].pk for x in out]
    regions = dict(Athlete.objects.filter(pk__in=ids).values_list("pk", "region__name"))
    for x in out:
        x["region"] = regions.get(x["athlete"].pk, "")
    return out


# --- 19. Пульс федерации (витрина) -----------------------------------------------------------------------------------

FIRST_FULL_SEASON = 2010          # раньше в базе только зарубежные старты сильнейших — для трендов не годится


@cached("pulse")
def pulse(season: int, sex: str = "", discipline_id: int | None = None) -> dict:
    from apps.athletes.models import Achievement

    from .models import AthleteSeason, DisciplineSeason

    def records_set(y):
        # «Исходный результат» — норматив, пока рекорда нет (дата — день загрузки списка), это не рекорд.
        # Один результат может быть сразу рекордом РБ и U23 — считается один раз.
        rows = (NationalRecord.objects.filter(date__year=y).exclude(athletes__iexact="Исходный результат")
                .values_list("sex", "discipline_id", "source_name", "result", "date", "athletes"))
        return len({(sx, d or name.replace(" (ш/т)", ""), res, day, who) for sx, d, name, res, day, who in rows})

    def tiles(y):
        qs = AthleteSeason.objects.filter(season=y)
        if sex:
            qs = qs.filter(sex=sex)
        active = qs.count()
        ds = DisciplineSeason.objects.filter(season=y).exclude(top10=None)
        if sex:
            ds = ds.filter(sex=sex)
        idx = [d.top10 for d in ds]
        medals = Achievement.objects.filter(date__year=y, place__in=["1", "2", "3"]).exclude(source="BLR")
        return {"active": active, "index": round(statistics.mean(idx)) if idx else None,
                "pb": round(qs.filter(pb_improved=True).count() / active * 100, 1) if active else None,
                "medals": medals.count(), "records": records_set(y)}
    now, before = tiles(season), tiles(season - 1)
    delta = {k: (now[k] - before[k]) if now[k] is not None and before[k] is not None else None for k in now}
    # кривая поколений: средние очки топ-10 и топ-50 по видам, по годам
    ds = DisciplineSeason.objects.filter(season__gte=FIRST_FULL_SEASON)
    if sex:
        ds = ds.filter(sex=sex)
    if discipline_id:
        ds = ds.filter(discipline_id=discipline_id)
    by_year = defaultdict(lambda: ([], []))
    for d in ds:
        if d.top10:
            by_year[d.season][0].append(d.top10)
        if d.top50:
            by_year[d.season][1].append(d.top50)
    years = sorted(by_year)
    curve = {"years": years, "top10": [round(statistics.mean(by_year[y][0])) if by_year[y][0] else None for y in years],
             "top50": [round(statistics.mean(by_year[y][1])) if by_year[y][1] else None for y in years]}
    # матрица видов: массовость × мастерство
    matrix = [{"x": d.athletes, "y": d.top10 or 0, "label": f"{d.discipline.name} {'м' if d.sex == 'M' else 'ж'}"}
              for d in DisciplineSeason.objects.filter(season=season, athletes__gte=3).select_related("discipline")
              if not sex or d.sex == sex]
    return {"now": now, "delta": delta, "curve": curve, "matrix": matrix,
            "built": AthleteSeason.objects.exists()}


# --- 20. Резерв и отсев (витрина) ------------------------------------------------------------------------------------

@cached("reserve")
def reserve(season: int, last_season: int) -> dict:
    from .models import AthleteSeason

    ages = defaultdict(dict)                       # спортсмен -> {возраст: сезон}
    sex_of, first_age = {}, {}
    for a, age, sx, first in AthleteSeason.objects.values_list("athlete_id", "age", "sex", "first"):
        ages[a][age] = True
        sex_of[a] = sx
        if first:
            first_age[a] = age
    births = dict(Athlete.objects.filter(pk__in=list(first_age)).values_list("pk", "birth_date"))
    funnel = {}
    for sx in ("M", "F"):
        start = [a for a, fa in first_age.items() if fa <= 14 and sex_of[a] == sx and last_season - births[a].year >= 22]
        row = {"start": len(start)}
        for age in (16, 18, 20, 22):
            n = sum(1 for a in start if any(x >= age for x in ages[a]))
            row[age] = round(n / len(start) * 100) if start else None
        funnel[sx] = row
    gone = Counter(AthleteSeason.objects.filter(last=True, season__lte=last_season - 2, age__gte=10, age__lte=40)
                   .values_list("age", flat=True))
    peak = gone.most_common(1)[0][0] if gone else None
    # прорыв: рост результата в процентах (как «Таланты», 14–22 года), не очки WA — иначе выпадают метания со снарядами
    grow = talents.__wrapped__(season, max_age=22, min_age=14, n=None)
    return {"funnel": funnel, "dropout": sorted(gone.items()), "peak": peak,
            "plus5": sum(r["pct"] >= 5 for r in grow), "plus10": sum(r["pct"] >= 10 for r in grow),
            "breakthrough": grow[:50]}


# --- 21. Операционный контроль ---------------------------------------------------------------------------------------

WIND_CODES = ["run-100", "run-200", "hurdles-100", "hurdles-110", "long-jump", "triple-jump"]
HEATS_CODES = ["run-60", "run-100", "run-200", "run-400", "hurdles-60", "hurdles-100", "hurdles-110", "run-200-sh", "run-400-sh"]


@cached("control")
def control(season: int) -> dict:
    from datetime import timedelta

    from apps.athletes.models import AthleteDocument, Coach

    from .models import AthleteSeason

    today = date.today()
    docs = list(AthleteDocument.objects.filter(valid_until__lte=today + timedelta(days=60))
                .select_related("athlete__region").order_by("valid_until"))
    for doc in docs:
        doc.days = (doc.valid_until - today).days
        doc.status = "red" if doc.days <= 30 else "yellow"
    res = ProtocolResult.objects.filter(date__year=season).exclude(source__in=["WA", "EA"])
    wind = res.filter(discipline__code__in=WIND_CODES, date__month__gte=4, date__month__lte=10)
    track = res.filter(discipline__code__in=HEATS_CODES)
    active = set(AthleteSeason.objects.filter(season=season).values_list("athlete_id", flat=True))
    with_coach = set(Coach.athletes.through.objects.filter(athlete_id__in=list(active)).values_list("athlete_id", flat=True))
    with_school = set(Athlete.objects.filter(pk__in=list(active)).exclude(school=None).values_list("pk", flat=True))
    with_rank = set(Athlete.objects.filter(pk__in=list(active)).exclude(rank="").values_list("pk", flat=True))

    def share(part, total):
        return {"n": part, "total": total, "pct": round(part / total * 100, 1) if total else None}
    health = [
        ("Спринт и прыжки на стадионе без ветра", share(wind.filter(wind=None).count(), wind.count())),
        ("Бег до 400 м и барьеры без раунда", share(track.filter(round="").count(), track.count())),
        ("Результаты без места", share(res.filter(place=None).count(), res.count())),
        ("Результаты без соревнования в справочнике", share(res.filter(archive_competition=None).count(), res.count())),
        ("Активные спортсмены без тренера", share(len(active - with_coach), len(active))),
        ("Активные спортсмены без учреждения", share(len(active - with_school), len(active))),
        ("Активные спортсмены без разряда в карточке", share(len(active - with_rank), len(active))),
    ]
    return {"docs": docs, "health": health, "today": today}
