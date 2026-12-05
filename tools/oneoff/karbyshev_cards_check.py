# Проверка (только чтение): профиль спортсмена показывает результаты Карбышева 04.12.2026
import re

from django.test import Client
from django.urls import reverse

from apps.athletes.models import ProtocolResult, SeasonBest

DRY = True

print("строк portal:6:", ProtocolResult.objects.filter(source__startswith="portal:6:").count())
c = Client(HTTP_HOST="portal.bfla.eu")
for pk in (16728, 16449, 17716):
    html = c.get(reverse("athletes:detail", args=[pk]), secure=True).content.decode()
    rows = [re.sub(r"<[^>]+>", " ", m) for m in re.findall(r"<tr data-year=\"2026\".*?</tr>", html, re.S) if "Карбышев" in m]
    print(pk, "строк Карбышева в «Результатах»:", len(rows))
    for r in rows:
        print("   ", " ".join(r.split())[:200])
    for sb in SeasonBest.objects.filter(athlete_id=pk, season=2026, competition__icontains="Карбышев"):
        print("   СБ", sb.discipline, sb.result)
