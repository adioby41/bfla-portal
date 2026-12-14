"""Аналитика чемпионатов РБ (зима/лето): клетки вкладки, все финалисты 1–8, участники (только чтение)."""
DRY = True
import json
from collections import defaultdict

from apps.analytics import services as s
from apps.analytics.models import ChampionshipGuest
from apps.analytics.views import ALLTIME_M, ALLTIME_F, INDOOR_M, INDOOR_F
from apps.athletes.models import ProtocolResult
from apps.athletes.services.national_titles import category
from apps.competitions.models import Discipline
from apps.scoring.services import wa

gaps = {False: 0, True: 0}
for sex, lists in (("M", (ALLTIME_M, INDOOR_M)), ("F", (ALLTIME_F, INDOOR_F))):
    for indoor, codes in ((False, lists[0]), (True, lists[1])):
        want = "Чемпионат Беларуси в помещении" if indoor else "Чемпионат Беларуси"
        for code, label in codes:
            d = Discipline.objects.filter(code=code).first()
            if not d:
                continue
            ch = s.championships.__wrapped__(d.pk, sex, indoor)
            for r in ch["rows"]:
                cells = []
                for p, c in zip(s.CHAMP_PLACES, r["cells"]):
                    if c is None:
                        if p <= 3 and r["year"] >= 2010:
                            gaps[indoor] += 1
                            print(f"ПУСТО {'зал' if indoor else 'ст'} {code} {sex} {r['year']} {p}")
                        cells.append(None)
                    else:
                        a = getattr(c, "athlete", None)
                        cells.append([p, float(c.value), c.result, a.pk if a else None,
                                      a.birth_date.year if a else None, str(a.region) if a else (c.affiliation or ""),
                                      a.full_name if a else c.full_name, getattr(c, "source", "") in ("WA", "EA")])
                print("C|" + json.dumps({"i": indoor, "s": sex, "c": code, "l": label, "y": r["year"], "cells": cells},
                                        ensure_ascii=False))
            # все участники и финалисты по протоколам (без WA)
            qs = (ProtocolResult.objects.filter(discipline=d, athlete__sex=sex, implement="").exclude(value=None)
                  .exclude(source__in=["WA", "EA"]).exclude(event_label__startswith="[многоб.]")
                  .filter(competition__iregex=r"чемпионат").select_related("athlete", "athlete__region"))
            part = defaultdict(set); fin = defaultdict(list)
            for r in qs.iterator(chunk_size=5000):
                if category(r.competition, r.date, d) != want:
                    continue
                part[r.date.year].add(r.athlete_id)
                if r.round in ("", "финал") and r.place and r.place <= 8:
                    fin[r.date.year].append([r.place, float(r.value), r.athlete_id, r.athlete.birth_date.year,
                                             str(r.athlete.region), float(r.wind) if r.wind is not None else None,
                                             wa.points(sex, code.replace("-sh", ""), float(r.value))])
            for y in sorted(part):
                print("P|" + json.dumps({"i": indoor, "s": sex, "c": code, "y": y, "n": len(part[y]),
                                         "f": sorted(fin[y])}, ensure_ascii=False))
print("ИТОГО пусто 1–3 (2010+): стадион", gaps[False], "зал", gaps[True])
