# Только чтение: участники Карбышева (№6), которых портал считает иностранцами (разряд не ставится).
from apps.athletes.models import Athlete
from apps.protocols.models import HeatEntry
from apps.protocols.services.results_apply import is_belarusian

DRY = True

ids = set(HeatEntry.objects.filter(heat__event__competition_id=6, is_relay=False).values_list("athlete_id", flat=True))
for a in Athlete.objects.filter(pk__in=ids).select_related("region", "citizenship").order_by("last_name"):
    if not is_belarusian(a):
        r = a.region
        print("F|" + "|".join(str(x) for x in (a.pk, a.last_name, a.first_name, a.birth_date,
              r and r.name, r and r.kind, a.citizenship and a.citizenship.name, getattr(a, "affiliation", ""),
              getattr(a, "updated_at", ""))))
