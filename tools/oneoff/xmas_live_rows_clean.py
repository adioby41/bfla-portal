# Рождественские старты (№27), 21.12.2026: в онлайне забега 2 (60 м Ж) висят строки из Lynx без времени и статуса
# (Яскевич, Гуляева, Дубаневич, Новаленко, Горбачева) — они не бежали в этом забеге. Убираем такие строки из
# уже пришедших забегов, где есть результаты. Строки с временем или статусом не трогаем.
from django.db import transaction

from apps.competitions.models import Competition
from apps.lynx.models import LiveRun

DRY = True
c = Competition.objects.get(pk=27)
with transaction.atomic():
    for run in LiveRun.objects.filter(competition=c):
        if not any(r.get("time") or r.get("status") for r in run.rows):
            continue
        keep = [r for r in run.rows if r.get("time") or r.get("status")]
        if len(keep) == len(run.rows):
            continue
        dropped = [(r.get("bib"), r.get("name")) for r in run.rows if r not in keep]
        print(f"{run.event.short_label if run.event else run.event_no} забег {run.heat}: убрано из онлайна", dropped)
        run.rows = keep
        run.save(update_fields=["rows"])
    if DRY:
        transaction.set_rollback(True)
        print("ПРОБНЫЙ ПРОГОН: ничего не записано")
