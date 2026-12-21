# Только чтение: длина Ж №27 — попытки FieldLynx и ввода результатов.
from apps.competitions.models import Competition
from apps.lynx.models import LiveAttempt
from apps.protocols.models import HeatEntry

DRY = True
c = Competition.objects.get(pk=27)
ev = c.events.get(pk=450)
print("вид", ev, "lynx", ev.lynx_number)
for i in HeatEntry.objects.filter(heat__event=ev).select_related("entry_row", "athlete", "heat").order_by("position"):
    print("ВВОД", i.heat.round, i.entry_row.bib, i.athlete.last_name, i.status, i.attempts, i.updated_at)
for a in LiveAttempt.objects.filter(competition=c, event_no=ev.lynx_number).order_by("bib", "attempt", "updated_at"):
    print("LYNX", a.event_no, a.round, a.bib, a.attempt, a.mark, a.kind, a.updated_at, a.approved_at)
