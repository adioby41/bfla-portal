# Только чтение: все результаты Карбышева (соревнование 6) для сверки с итоговым PDF.
import json
from apps.competitions.models import CompetitionEvent
from apps.protocols.models import HeatEntry

DRY = True
for e in CompetitionEvent.objects.filter(competition_id=6).select_related("discipline", "age_group").order_by("pk"):
    print("EV", json.dumps({"id": e.pk, "code": e.discipline.code, "sex": e.sex, "cat": e.age_group.category,
                            "off": str(e.results_official_at or ""), "offr": e.official_round}, ensure_ascii=False))
    qs = (HeatEntry.objects.filter(heat__event=e)
          .select_related("heat", "entry_row", "athlete").order_by("heat__round", "heat__number", "position"))
    for i in qs:
        print("HE", json.dumps({"ev": e.pk, "id": i.pk, "r": i.heat.round, "h": i.heat.number, "pos": i.position,
                                "bib": i.entry_row.bib, "leg": i.entry_row.relay_leg, "name": i.athlete.full_name,
                                "st": i.status, "res": i.result, "pl": i.place, "rk": i.rank, "att": i.attempts,
                                "w": str(i.wind) if i.wind is not None else None,
                                "team": i.entry_row.team},
                               ensure_ascii=False, default=str))
