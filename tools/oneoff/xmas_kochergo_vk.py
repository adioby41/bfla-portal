# Рождественские старты (№27), 60 м М: Кочерго Матвей (№86) вне конкурса (Дима, 21.12.2026; в протоколе секретаря в/к).
from django.db import transaction

from apps.competitions.models import Competition
from apps.entries.models import EntryRow
from apps.protocols.models import HeatEntry
from apps.protocols.services import results_apply

DRY = True
c = Competition.objects.get(pk=27)
rows = list(EntryRow.entered(c).filter(athlete__last_name="Кочерго", athlete__first_name__startswith="Матв",
                                       event__discipline__name="60 м", event__sex="M").select_related("athlete", "event"))
print("найдено:", [(r.pk, r.athlete.full_name, r.bib, r.participation) for r in rows])
assert len(rows) == 1
r = rows[0]
with transaction.atomic():
    r.participation = EntryRow.Participation.OUT_OF_COMPETITION
    r.save(update_fields=["participation"])
    results_apply.recompute_event(r.event)
    for i in HeatEntry.objects.filter(heat__event=r.event, place__gte=12).select_related("athlete").order_by("place")[:6]:
        print("после:", i.place, i.athlete.last_name, i.result)
    print("Кочерго:", HeatEntry.objects.get(entry_row=r).place, HeatEntry.objects.get(entry_row=r).result)
    if DRY:
        transaction.set_rollback(True)
        print("ПРОБНЫЙ ПРОГОН: ничего не записано")
