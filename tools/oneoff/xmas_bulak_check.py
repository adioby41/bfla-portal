# Рождественские старты (№27), 21.12.2026: только чтение — Булак Алина во всех видах и её места.
from apps.competitions.models import Competition
from apps.entries.models import EntryRow
from apps.protocols.models import HeatEntry

DRY = True
c = Competition.objects.get(pk=27)
for r in EntryRow.entered(c).filter(athlete__last_name="Булак").select_related("athlete", "event"):
    print("БУЛАК", r.event.short_label, "| участие", r.participation, "| scoring", r.scoring_part(), "| №", r.bib)
for i in HeatEntry.objects.filter(heat__event__competition=c, entry_row__athlete__last_name="Булак").select_related("heat__event", "entry_row"):
    print("БУЛАК_ИТОГ", i.heat.event.short_label, "| место", i.place, "| результат", i.result, "| статус", i.status)
