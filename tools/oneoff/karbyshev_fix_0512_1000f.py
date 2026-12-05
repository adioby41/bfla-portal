# Карбышев 05.12: исправление 1000 м девушки U18 после karbyshev_fix_0512_morning (Свистун попала в лишний забег).
# Оставляем одну запись Свистун в забеге 2 (круг, где остальные), лишний забег удаляем.
from django.db import transaction

from apps.competitions.models import CompetitionEvent
from apps.protocols.models import Heat, HeatEntry

DRY = True

with transaction.atomic():
    e = CompetitionEvent.objects.get(competition_id=6, discipline__code="run-1000-sh", sex="F", age_group__category="U18")
    for h in e.heats.all():
        print("ДО", h.pk, "круг", h.round, "№", h.number, [(i.pk, i.position, i.entry_row.bib) for i in h.entries.order_by("position")])
    main_round = Heat.objects.filter(event=e, number=1).values_list("round", flat=True).get()
    target = Heat.objects.get(event=e, round=main_round, number=2)
    items = list(HeatEntry.objects.filter(heat__event=e, entry_row__bib=526).select_related("heat"))
    keep = next(i for i in items if i.heat.round == main_round)
    for i in items:
        if i.pk != keep.pk:
            assert not (i.result or i.status)
            i.delete()
    keep.heat = target
    keep.position = 10
    keep.save(update_fields=["heat", "position"])
    for h in e.heats.all():
        if h.round != main_round and not h.entries.exists():
            print("удаляю пустой забег", h.pk, h.round, h.number)
            h.delete()
    for h in e.heats.all():
        print("ПОСЛЕ", h.label, [(i.position, i.entry_row.bib, i.athlete.last_name) for i in h.entries.order_by("position")])
    if DRY:
        transaction.set_rollback(True)
        print("ПРОБНЫЙ ПРОГОН")
