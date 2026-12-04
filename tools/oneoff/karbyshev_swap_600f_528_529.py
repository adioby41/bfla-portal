# Турнир Карбышева (№6), 600 м девушки U16: поменять местами №528 и №529 (забег и дорожку), по просьбе Димы 04.12.2026.
from django.db import transaction

from apps.protocols.models import HeatEntry

DRY = True

with transaction.atomic():
    items = {i.entry_row.bib: i for i in HeatEntry.objects.select_related("heat", "entry_row", "athlete")
             .filter(heat__event__competition_id=6, heat__event__discipline__code="run-600-sh",
                     heat__event__sex="F", entry_row__bib__in=[528, 529])}
    for bib, i in sorted(items.items()):
        print("ДО", bib, i.athlete.full_name, i.heat.event.age_group.category, "забег", i.heat.number, "дорожка", i.position,
              "результат", i.result or i.status or "-")
    a, b = items[528], items[529]
    assert a.heat.event_id == b.heat.event_id
    assert not (a.result or a.status or b.result or b.status), "уже есть результат"
    a.heat, b.heat = b.heat, a.heat
    a.position, b.position = b.position, a.position
    a.save(update_fields=["heat", "position"])
    b.save(update_fields=["heat", "position"])
    for bib in (528, 529):
        i = HeatEntry.objects.select_related("heat", "athlete").get(pk=items[bib].pk)
        print("ПОСЛЕ", bib, i.athlete.full_name, "забег", i.heat.number, "дорожка", i.position)
    if DRY:
        transaction.set_rollback(True)
        print("ПРОБНЫЙ ПРОГОН")
