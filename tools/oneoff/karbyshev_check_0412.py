# Только чтение: сколько участников в забегах соревнования №6 и открываются ли страницы стартовых.
from django.test import Client

from apps.competitions.models import Competition
from apps.protocols.models import HeatEntry

DRY = True
c = Competition.objects.get(pk=6)
print("start_published_at", c.start_published_at)
total = 0
for e in c.events.select_related("discipline", "age_group").order_by("start_at"):
    n = HeatEntry.objects.filter(heat__event=e).count()
    total += n
    if n:
        print(e.pk, e.age_group.category, e.sex, e.discipline.code, "забегов", e.heats.count(), "участников", n)
print("ВСЕГО", total)
cl = Client(HTTP_HOST="portal.bfla.eu")
for url in (f"/competitions/{c.pk}/", f"/live/{c.pk}/"):
    try:
        r = cl.get(url, secure=True)
        print(url, r.status_code, len(r.content))
    except Exception as exc:
        print(url, "ERR", exc)
