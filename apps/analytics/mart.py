"""Витрина аналитики: спортсмен × сезон и вид × сезон. Считается один раз после загрузки протоколов
(manage.py build_athlete_seasons), экраны «Пульс», «Резерв и отсев» читают уже готовые строки."""

from __future__ import annotations

import statistics
from collections import defaultdict

from django.db import transaction
from django.db.models import Count
from django.db.models.functions import ExtractYear

from apps.athletes.models import Athlete, ProtocolResult, SeasonBest
from apps.athletes.services.wa_points import best_points

from .models import AthleteSeason, DisciplineSeason


def _mean(values):
    return round(statistics.mean(values)) if values else None


@transaction.atomic
def build() -> dict:
    people = {a: (b, s, r) for a, b, s, r in Athlete.objects.values_list("pk", "birth_date", "sex", "region_id")}
    starts = {(r["athlete_id"], r["y"]): r["n"] for r in ProtocolResult.objects.annotate(y=ExtractYear("date"))
              .values("athlete_id", "y").annotate(n=Count("id"))}
    best: dict[tuple, tuple] = {}                  # (спортсмен, сезон) -> (очки, вид)
    per_disc: dict[tuple, list] = defaultdict(list)
    history: dict[tuple, list] = defaultdict(list)  # (спортсмен, вид) -> [(сезон, значение)]
    for sb in SeasonBest.objects.exclude(value=None).select_related("athlete", "discipline").iterator(chunk_size=5000):
        if sb.hand_timed or sb.implement:
            continue
        history[(sb.athlete_id, sb.discipline_id)].append((sb.season, sb.value, sb.discipline.lower_is_better))
        pts = best_points(sb, sb.athlete)
        if not pts:
            continue
        per_disc[(sb.discipline_id, sb.season, sb.athlete.sex)].append(pts)
        if pts > best.get((sb.athlete_id, sb.season), (0, None))[0]:
            best[(sb.athlete_id, sb.season)] = (pts, sb.discipline_id)
    improved = set()
    for (a, _), rows in history.items():
        rows.sort()
        top = rows[0][1]
        for season, value, lower in rows[1:]:
            if (value < top) if lower else (value > top):
                improved.add((a, season))
                top = value
    seasons_of = defaultdict(list)
    for a, y in starts:
        seasons_of[a].append(y)
    rows = []
    for (a, y), n in starts.items():
        if a not in people:
            continue
        birth, sex, region = people[a]
        pts, disc = best.get((a, y), (None, None))
        prev = best.get((a, y - 1), (None,))[0]
        rows.append(AthleteSeason(athlete_id=a, season=y, age=y - birth.year, sex=sex, region_id=region, starts=n,
                                  best_wa=pts, best_discipline_id=disc,
                                  wa_change=pts - prev if pts and prev else None, pb_improved=(a, y) in improved,
                                  first=y == min(seasons_of[a]), last=y == max(seasons_of[a])))
    AthleteSeason.objects.all().delete()
    AthleteSeason.objects.bulk_create(rows, batch_size=5000)
    disc_rows = []
    for (d, y, sex), pts in per_disc.items():
        pts.sort(reverse=True)
        disc_rows.append(DisciplineSeason(discipline_id=d, season=y, sex=sex, athletes=len(pts),
                                          top10=_mean(pts[:10]) if len(pts) >= 10 else None,
                                          top50=_mean(pts[:50]) if len(pts) >= 50 else None))
    DisciplineSeason.objects.all().delete()
    DisciplineSeason.objects.bulk_create(disc_rows, batch_size=5000)
    return {"спортсмен×сезон": len(rows), "вид×сезон": len(disc_rows)}
