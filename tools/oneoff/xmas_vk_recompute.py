# Рождественские старты (№27): пересчёт мест после выкладки PR 248 — вне конкурса (в/к) без места, в конце протокола.
# Дима 21.12.2026: Булак в пятерном прыжке выступала вне конкурса.
from django.db import transaction

from apps.competitions.models import Competition
from apps.protocols.models import HeatEntry
from apps.protocols.services import results_apply

DRY = True
c = Competition.objects.get(pk=27)
vk = list(HeatEntry.objects.filter(heat__event__competition=c, entry_row__participation="vk")
          .select_related("athlete", "heat__event__discipline"))
for i in vk:
    print("в/к:", i.heat.event, i.athlete, "место было", i.place, i.result)
with transaction.atomic():
    for event in {i.heat.event for i in vk}:
        results_apply.recompute_event(event)
        rows = HeatEntry.objects.filter(heat__event=event).select_related("athlete").order_by("place")
        print(event, [(r.athlete.last_name, r.place, r.result) for r in rows])
    if DRY:
        transaction.set_rollback(True)
        print("ПРОБНЫЙ ПРОГОН: ничего не записано")
