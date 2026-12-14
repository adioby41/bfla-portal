# «Рождественские старты» (№27): один день 21.12.2026 (Дима, 14.12.2026)
from datetime import date

from django.db import transaction

from apps.competitions.models import Competition

DRY = True

with transaction.atomic():
    c = Competition.objects.get(pk=27)
    assert "Рождеств" in c.name
    print("было:", c.start_date, c.end_date)
    c.start_date = c.end_date = date(2026, 12, 21)
    c.save(update_fields=["start_date", "end_date"])
    print("стало:", c.start_date, c.end_date, "| виды вне 21.12:",
          c.events.exclude(start_at__date=date(2026, 12, 21)).count())
    if DRY:
        transaction.set_rollback(True)
        print("ПРОБНЫЙ ПРОГОН: ничего не записано")
