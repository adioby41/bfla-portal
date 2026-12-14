# РЦОП по лёгкой атлетике (Минск): по виражу 4 дорожки (Дима, 14.12.2026)
from django.db import transaction

from apps.competitions.models import Venue

DRY = True

with transaction.atomic():
    v = Venue.objects.get(name="РЦОП по лёгкой атлетике")
    print("было:", v.summary())
    v.oval_lanes = 4
    v.save(update_fields=["oval_lanes"])
    print("стало:", v.summary(), "| соревнования:", list(v.competitions.values_list("pk", flat=True)))
    if DRY:
        transaction.set_rollback(True)
        print("ПРОБНЫЙ ПРОГОН: ничего не записано")
