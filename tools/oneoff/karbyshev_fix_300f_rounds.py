# Карбышев 05.12: 300 м девушки U16, забеги 13-16 попали в круг «финал», переносим в круг забегов, как 1-12.
from django.db import transaction

from apps.competitions.models import CompetitionEvent
from apps.protocols.models import Heat

DRY = True

with transaction.atomic():
    e = CompetitionEvent.objects.get(competition_id=6, discipline__code="run-300-sh", sex="F", age_group__category="U16")
    main = Heat.objects.get(event=e, number=1).round
    for h in e.heats.exclude(round=main):
        assert not Heat.objects.filter(event=e, round=main, number=h.number).exists()
        assert not any(i.result or i.status for i in h.entries.all())
        h.round = main
        h.save(update_fields=["round"])
    for h in e.heats.order_by("number"):
        print(h.round, h.label, h.entries.count())
    if DRY:
        transaction.set_rollback(True)
        print("ПРОБНЫЙ ПРОГОН")
