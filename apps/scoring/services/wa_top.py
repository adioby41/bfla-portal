"""Топ-10 по очкам WA на взрослых стартах: появляется, когда есть результаты хотя бы одного взрослого вида."""

from __future__ import annotations

from apps.competitions.models import Competition
from apps.protocols.models import HeatEntry

from . import wa

FIELD_GROUPS = ("jump_h", "jump_v", "throw")


def adult_events(competition: Competition, official_only: bool = False) -> list:
    return [e for e in competition.events.select_related("discipline", "age_group")
            if e.age_group.category == "SEN" and e.discipline.group not in ("relay", "combined")
            and (not official_only or e.results_official_at is not None)]


def performances(competition: Competition, official_only: bool = False) -> tuple[list[wa.Performance], bool]:
    """Лучшие результаты спортсменов по видам и признак «есть хоть один результат»."""
    best: dict[tuple[int, int], tuple[float, HeatEntry]] = {}
    events = adult_events(competition, official_only)
    done = False
    by_event_items: dict[int, list[HeatEntry]] = {}
    # один запрос на все взрослые виды, а не по запросу на вид
    for item in (HeatEntry.objects.filter(heat__event__in=[e.pk for e in events])
                 .select_related("athlete__region", "athlete__school", "heat")):
        by_event_items.setdefault(item.heat.event_id, []).append(item)
    for event in events:
        has_result = False
        field = event.discipline.group in FIELD_GROUPS
        for item in by_event_items.get(event.pk, []):
            if item.status or item.void_reason or item.result_value is None:
                continue
            has_result = True
            value = float(item.result_value)
            key = (event.pk, item.athlete_id)
            old = best.get(key)
            if old is None or (value > old[0] if field else value < old[0]):
                best[key] = (value, item)
        done = done or has_result
    by_event = {e.pk: e for e in events}
    out = []
    for (event_id, _), (value, item) in best.items():
        event = by_event[event_id]
        sex = event.sex if event.sex in ("M", "F") else item.athlete.sex
        out.append(wa.Performance(athlete=item.athlete.full_name, team=item.athlete.region.name, sex=sex,
                                  code=event.discipline.code, mark=item.result or value, label=event.discipline.name))
    return out, done


def top10(competition: Competition, official_only: bool = False) -> dict:
    perf, done = performances(competition, official_only)
    return {"done": done, "men": wa.top(perf, "M"), "women": wa.top(perf, "F")}
