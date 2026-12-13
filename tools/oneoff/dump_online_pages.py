"""Только чтение: HTML страниц «Онлайн» Карбышева (гость) в лог для скриншотов: высота, длина, ядро, спринт, бег."""
DRY = True
import base64
import gzip

from django.test import Client
from django.test.utils import override_settings

from apps.competitions.models import Competition

comp = Competition.objects.get(pk=6)
want = [("jump_v", "HJ"), ("jump_h", "LJ"), ("throw", "SP"), ("run", "60"), ("run", "LONG")]
events = list(comp.events.select_related("discipline", "age_group").filter(heats__isnull=False).distinct())
picked = []
for group, tag in want:
    cands = [e for e in events if e.discipline.group == group]
    if tag == "HJ":
        cands = [e for e in cands if "шест" not in e.discipline.name.lower()] or cands
    if tag == "SP":
        cands = [e for e in cands if "ядр" in e.discipline.name.lower()] or cands
    if tag == "60":
        cands = [e for e in cands if (e.discipline.distance_m or 0) <= 60] or cands
    if tag == "LONG":
        cands = [e for e in cands if (e.discipline.distance_m or 0) >= 800] or cands
    cands.sort(key=lambda e: -e.heats.count() if tag != "LONG" else -(e.discipline.distance_m or 0))
    if cands:
        picked.append((tag, cands[0]))
c = Client(HTTP_HOST="portal.bfla.eu")
with override_settings(ALLOWED_HOSTS=["*"]):
    for tag, e in picked:
        r = c.get(f"/competitions/6/online/event/{e.pk}/", secure=True)
        print("PAGE", tag, e.pk, e.discipline.name, e.get_sex_display(), e.age_group, r.status_code)
        data = base64.b64encode(gzip.compress(r.content)).decode()
        print(f"BEGIN {tag}")
        for i in range(0, len(data), 4000):
            print("D", data[i:i + 4000])
        print(f"END {tag}")
