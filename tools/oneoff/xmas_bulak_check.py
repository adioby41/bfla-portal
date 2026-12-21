# Рождественские старты (№27): проверка Булак, пересчёт пятерного в пробном прогоне (ничего не пишется).
from django.db import transaction

from apps.competitions.models import Competition
from apps.entries.models import EntryRow
from apps.protocols.models import HeatEntry
from apps.protocols.services import results_apply

DRY = True
c = Competition.objects.get(pk=27)
ev = c.events.get(discipline__name__icontains="Пятерной", sex="F")
with transaction.atomic():
    print("ДО", [(i.entry_row.athlete.last_name, i.place, i.entry_row.participation, i.entry_row.region_part, i.entry_row.region_id, i.entry_row.region2_part, i.entry_row.region2_id) for i in HeatEntry.objects.filter(heat__event=ev).select_related("entry_row__athlete") if i.entry_row.athlete.last_name == "Булак"])
    results_apply.recompute_event(ev)
    print("ПОСЛЕ", [(i.entry_row.athlete.last_name, i.place) for i in HeatEntry.objects.filter(heat__event=ev).select_related("entry_row__athlete") if i.entry_row.athlete.last_name == "Булак"])
    print("ev", ev, "official", ev.results_official_at, "review", ev.review_at)
    transaction.set_rollback(True)
    print("ПРОБНЫЙ ПРОГОН: ничего не записано")
