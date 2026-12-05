# Карбышев, 04.12, диск юноши 1 гр.: Шевчук Матвей №139 NM -> DNS (решение Димы 05.12.2026).
from django.db import transaction

from apps.protocols.models import HeatEntry

DRY = True

with transaction.atomic():
    i = HeatEntry.objects.select_related("athlete", "heat__event__discipline").get(pk=8154)
    assert i.athlete.last_name == "Шевчук" and i.heat.event_id == 166, (i.athlete, i.heat.event_id)
    print("БЫЛО", i.status, i.result, i.place, i.attempts)
    i.status = HeatEntry.Status.DNS
    i.result = "DNS"
    i.result_value = None
    i.place = None
    i.rank = ""
    i.attempts = []
    i.save()
    i.refresh_from_db()
    print("СТАЛО", i.status, i.result, i.place, i.attempts)
    if DRY:
        transaction.set_rollback(True)
        print("ПРОБНЫЙ ПРОГОН, откат")
