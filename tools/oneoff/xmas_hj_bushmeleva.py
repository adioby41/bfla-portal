# Рождественские старты (№27), высота Ж: Бушмелева Мария (№21), дали жёлтую, не красную карточку (Дима, 21.12).
# Снимаем DQ, результат по попыткам 1.60, 2 место. Попытки не трогаем.
from django.db import transaction

from apps.competitions.models import Competition
from apps.protocols.models import HeatEntry
from apps.protocols.services import results_apply

DRY = True
c = Competition.objects.get(pk=27)
ev = c.events.get(discipline__name__icontains="высот", sex="F")
item = HeatEntry.objects.get(heat__event=ev, entry_row__athlete__last_name="Бушмелева")
print("до:", item.status, "|", item.void_reason, "|", item.attempts, "| место", item.place, "| рез", item.result)
with transaction.atomic():
    item.status = ""
    item.void_reason = ""
    item.save()
    results_apply.recompute_event(ev)
    for i in HeatEntry.objects.filter(heat__event=ev).select_related("entry_row", "athlete").order_by("place", "position"):
        print("после HJ Ж", i.athlete.last_name, "| место", i.place, "| рез", i.result, "| статус", i.status)
    if DRY:
        transaction.set_rollback(True)
        print("ПРОБНЫЙ ПРОГОН: ничего не записано")
