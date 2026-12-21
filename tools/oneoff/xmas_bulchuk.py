# Рождественские старты (№27), 21.12.2026, Дима: «Бульчук везде не вк». Участие Бульчук Марии во всех видах:
# в/к меняем на «л» (лично), остальное не трогаем. Места пересчитываем по видам, где она была.
from django.db import transaction

from apps.competitions.models import Competition
from apps.entries.models import EntryRow
from apps.protocols.services import results_apply

DRY = True
c = Competition.objects.get(pk=27)
rows = list(EntryRow.entered(c).filter(athlete__last_name__istartswith="Бульчук").select_related("athlete", "event__discipline", "region", "region2"))
for r in rows:
    print("до:", r.pk, r.athlete.full_name, r.event.short_label, "участие", r.participation, "1-я обл", r.first_part, "2-я", r.second_part, "scoring", r.scoring_part(), "№", r.bib)
with transaction.atomic():
    events = set()
    for r in rows:
        if r.scoring_part() != EntryRow.Participation.OUT_OF_COMPETITION:
            continue
        r.participation = EntryRow.Participation.PERSONAL
        if r.region_part == EntryRow.Participation.OUT_OF_COMPETITION:
            r.region_part = EntryRow.Participation.PERSONAL
        if r.region2_part == EntryRow.Participation.OUT_OF_COMPETITION:
            r.region2_part = EntryRow.Participation.PERSONAL
        r.save()
        print("  поправлено:", r.event.short_label)
        events.add(r.event)
    for ev in events:
        results_apply.recompute_event(ev)
    if DRY:
        transaction.set_rollback(True)
        print("ПРОБНЫЙ ПРОГОН: ничего не записано")
