# Рождественские старты (№27), 21.12.2026: шест Ж по бумажному протоколу (фото Димы 21.12):
# Матвиевская Яна №108: 3.20 XO, 3.40 XXO, 3.60 XXX = 3.40; Евтушенко 58, Мартысевич 106, Мудрагель 122, Ашомко 9, Моцар 121 — DNS.
from django.db import transaction

from apps.competitions.models import Competition
from apps.protocols.models import HeatEntry
from apps.protocols.services import results_apply

DRY = True
c = Competition.objects.get(pk=27)
ev = c.events.get(pk=452)
print("вид:", ev, ev.discipline.code, ev.sex)
assert ev.discipline.code == "pole-vault" and ev.sex == "F"
items = {i.entry_row.bib: i for i in HeatEntry.objects.filter(heat__event=ev).select_related("entry_row", "athlete")}
for b, i in sorted(items.items()):
    print("до:", b, i.athlete.last_name, "| статус", i.status, "| попытки", i.attempts, "| место", i.place)
assert set(items) == {58, 106, 108, 122, 9, 121}, set(items)
with transaction.atomic():
    for b, i in items.items():
        if b == 108:
            i.status = ""
            i.attempts = {"3.20": "XO", "3.40": "XXO", "3.60": "XXX"}
        else:
            i.status = "DNS"
            i.attempts = {}
        i.save()
    results_apply.recompute_event(ev)
    for i in HeatEntry.objects.filter(heat__event=ev).select_related("entry_row", "athlete").order_by("place", "position"):
        print("после:", i.entry_row.bib, i.athlete.last_name, "| место", i.place, "| рез", i.result, "| статус", i.status,
              "| попытки", i.attempts)
    if DRY:
        transaction.set_rollback(True)
        print("ПРОБНЫЙ ПРОГОН: ничего не записано")
