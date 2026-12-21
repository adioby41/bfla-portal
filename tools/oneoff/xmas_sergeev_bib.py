# Рождественские старты (№27): Сергееву Тимуру номер 145 (Дима, 21.12.2026; в протоколе секретаря 145).
from django.db import transaction

from apps.competitions.models import Competition
from apps.entries.models import EntryRow

DRY = True
c = Competition.objects.get(pk=27)
rows = EntryRow.entered(c)
print("с номером 145:", [(r.athlete.last_name, r.athlete.first_name, r.event.discipline.name, r.event.sex) for r in rows.filter(bib=145)])
mine = list(rows.filter(athlete__last_name="Сергеев", athlete__first_name="Тимур").select_related("event__discipline"))
for r in mine:
    print("до:", r.pk, r.event.discipline.name, r.event.sex, r.bib)
with transaction.atomic():
    for r in mine:
        r.bib = 145
        r.save(update_fields=["bib"])
    for r in rows.filter(bib=145).select_related("athlete", "event__discipline"):
        print("после:", r.athlete.last_name, r.athlete.first_name, r.event.discipline.name, r.event.sex, r.bib)
    if DRY:
        transaction.set_rollback(True)
        print("ПРОБНЫЙ ПРОГОН: ничего не записано")
