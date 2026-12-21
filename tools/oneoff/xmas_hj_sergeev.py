# Рождественские старты (№27), 21.12.2026: высота М, протокол секретаря: Сергеев Тимур 2.05 (2 место, 195 o, 200 o, 205 o, 210 xxx).
# На портале он DNS без попыток. Вносим попытки из протокола; номер не трогаем (Дима: номер уточнит).
from django.db import transaction

from apps.competitions.models import Competition
from apps.protocols.models import HeatEntry
from apps.protocols.services import results_apply

DRY = True
c = Competition.objects.get(pk=27)
ev = c.events.get(discipline__name__icontains="высот", sex="M")
item = HeatEntry.objects.get(heat__event=ev, entry_row__athlete__last_name="Сергеев", entry_row__athlete__first_name="Тимур")
print("до:", item.status, item.attempts, item.place)
with transaction.atomic():
    item.status = ""
    item.attempts = {"1.95": "O", "2.00": "O", "2.05": "O", "2.10": "XXX"}
    item.save()
    results_apply.recompute_event(ev)
    for i in HeatEntry.objects.filter(heat__event=ev).select_related("entry_row", "athlete").order_by("place", "position"):
        print("после HJ", i.athlete.last_name, "| место", i.place, "| рез", i.result, "| статус", i.status)
    if DRY:
        transaction.set_rollback(True)
        print("ПРОБНЫЙ ПРОГОН: ничего не записано")
