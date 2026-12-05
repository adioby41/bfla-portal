# Только чтение: все строки архива из протокола ПРБ 2011-2012 (16-17.06.2026) — для сверки с PDF
import json
from apps.athletes.models import ProtocolResult, ArchiveCompetition, PersonalBest, SeasonBest

DRY = True
SRC = "2026__июнь__ПРБ 15-16.06.2026.pdf"
qs = ProtocolResult.objects.filter(source=SRC).select_related("athlete", "discipline").order_by("discipline__code", "round", "place")
for r in qs:
    a = r.athlete
    print("ROW " + json.dumps({"id": r.pk, "aid": a.pk, "last": a.last_name, "first": a.first_name, "dob": a.birth_date.isoformat(),
                               "sex": a.sex, "status": a.status, "code": r.discipline.code, "result": r.result, "value": str(r.value),
                               "wind": str(r.wind) if r.wind is not None else None, "date": r.date.isoformat(), "round": r.round,
                               "place": r.place, "label": r.event_label, "impl": r.implement,
                               "arch": r.archive_competition_id, "hidden": getattr(r, "hidden", None)}, ensure_ascii=False))
print("ВСЕГО", qs.count())
print([f.name for f in ProtocolResult._meta.fields])
a = ArchiveCompetition.objects.get(pk=45)
print({f.name: str(getattr(a, f.name))[:200] for f in ArchiveCompetition._meta.fields})
