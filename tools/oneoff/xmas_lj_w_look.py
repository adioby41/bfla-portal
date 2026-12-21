# Только чтение: попытки FieldLynx №27 с 12:08 до 12:45 UTC по всем видам, и состояние секторов.
from datetime import datetime, timezone as tz

from apps.competitions.models import Competition
from apps.lynx.models import LiveAttempt, LiveState

DRY = True
c = Competition.objects.get(pk=27)
lo, hi = datetime(2026, 12, 21, 12, 8, tzinfo=tz.utc), datetime(2026, 12, 21, 12, 45, tzinfo=tz.utc)
for a in LiveAttempt.objects.filter(competition=c, updated_at__range=(lo, hi)).order_by("updated_at"):
    print("LYNX", a.event_no, a.round, a.bib, a.attempt, a.height, a.mark, a.kind, a.cell, a.name, a.updated_at)
for a in LiveAttempt.objects.filter(competition=c, bib__in=[79, 38, 44, 150]).order_by("event_no", "bib", "attempt"):
    print("BIB", a.event_no, a.round, a.bib, a.attempt, a.mark, a.kind, a.updated_at)
for s in LiveState.objects.filter(competition=c):
    print("STATE", s.notebook, s.event_no, s.bib, s.attempt, s.called_at)
