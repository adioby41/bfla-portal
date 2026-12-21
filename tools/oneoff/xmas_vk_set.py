# Рождественские старты (№27), 21.12.2026, Дима: поставить участие «в/к» (вне конкурса).
# Булак Алина, Бурнович Илья, Левчик, Гапов, Лукьянов, Штытько; Чеботарева и Алексеева, если они спортсмены
# (строки заявки с участием «л» или «к»). Меняем строки заявки видов соревнования, места пересчитываем.
from django.db import transaction

from apps.competitions.models import Competition
from apps.entries.models import EntryRow
from apps.protocols.services import results_apply

DRY = True
NAMES = [("Булак", None), ("Бурнович", None), ("Левчик", None), ("Гапов", None), ("Лукьянов", None),
         ("Штытько", None), ("Чеботарева", None), ("Алексеева", None)]
c = Competition.objects.get(pk=27)
rows = []
for last, _ in NAMES:
    found = list(EntryRow.entered(c).filter(athlete__last_name__istartswith=last).select_related("athlete", "event__discipline"))
    print(last, "->", [(r.pk, r.athlete.full_name, r.bib, r.event.short_label, r.participation, r.athlete.status) for r in found])
    rows += found
with transaction.atomic():
    events = set()
    for r in rows:
        if r.participation == EntryRow.Participation.OUT_OF_COMPETITION:
            continue
        r.participation = EntryRow.Participation.OUT_OF_COMPETITION
        r.save(update_fields=["participation"])
        print("  в/к:", r.athlete.full_name, r.event.short_label)
        events.add(r.event)
    for ev in events:
        results_apply.recompute_event(ev)
    if DRY:
        transaction.set_rollback(True)
        print("ПРОБНЫЙ ПРОГОН: ничего не записано")
