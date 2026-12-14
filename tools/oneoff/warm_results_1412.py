"""Прогреть вкладку «Результаты» недавних соревнований (пишет только кеш Redis) и замерить её из кеша."""
DRY = True
import time
from django.test import Client
from apps.competitions.views import warm_results_tabs
t = time.perf_counter(); n = warm_results_tabs(); print("warmed", n, round(time.perf_counter() - t, 1), "s")
from django.utils import timezone
from apps.competitions.models import Competition
comp = Competition.objects.filter(published=True, start_date__lte=timezone.localdate()).order_by("-start_date", "-pk").first()
c = Client(HTTP_HOST="portal.bfla.eu", HTTP_X_SPEED_PROBE="1")
for i in range(3):
    t = time.perf_counter(); r = c.get(f"/competitions/{comp.pk}/?tab=results", secure=True)
    print("results tab", r.status_code, round((time.perf_counter() - t) * 1000), "ms")
