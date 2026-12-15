"""Только чтение: Кислюк после записи Рождественских 2025."""
DRY = True
from apps.athletes.models import Athlete, ProtocolResult
k = Athlete.objects.get(pk=213)
for r in ProtocolResult.objects.filter(athlete=k, date__year=2025, date__month=12).select_related("discipline"):
    print("ROW", r.date, r.discipline.code, r.result, r.place, r.competition, r.source, r.archive_competition_id)
print("PB", list(k.personalbests.filter(discipline__code="run-1000-sh").values_list("result", "date")))
print("SB", list(k.seasonbests.filter(discipline__code="run-1000-sh").values_list("result", "date")))
from django.test import Client
from django.urls import reverse
try:
    url = k.get_absolute_url()
except Exception:
    url = f"/athletes/{k.pk}/"
resp = Client(HTTP_HOST="portal.bfla.eu").get(url, follow=True)
html = resp.content.decode()
print("PAGE", url, resp.status_code, "Рождественские" in html, "2:52.27" in html or "2.52,27" in html)
