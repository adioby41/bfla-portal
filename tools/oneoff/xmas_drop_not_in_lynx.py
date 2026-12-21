# Рождественские старты (№27), 21.12.2026, Дима: «убери всех кого не было в фотофинише».
# В забегах, которые уже пришли из FinishLynx с результатами, убираем с портала участников, у кого в Lynx нет
# ни времени, ни статуса (DNS/DNF/DQ). Без результата на портале — вместе со строкой вида.
from django.db import transaction

from apps.competitions.models import Competition
from apps.entries.services import open_start
from apps.lynx.models import LiveRun
from apps.protocols.models import HeatEntry
from apps.protocols.services import results_apply

DRY = True
c = Competition.objects.get(pk=27)
with transaction.atomic():
    touched = set()
    for run in LiveRun.objects.filter(competition=c, event__isnull=False).select_related("event__discipline"):
        ev = run.event
        if ev.discipline.group not in ("run", "hurdles", "steeple", "walk"):
            continue
        ran = {r["bib"] for r in run.rows if r.get("bib") and (r.get("time") or r.get("status"))}
        if not ran:
            continue                                         # забег ещё не бежали
        items = HeatEntry.objects.filter(heat__event=ev, heat__round=run.round, heat__number=run.heat) \
            .select_related("entry_row", "athlete")
        for i in items:
            if i.entry_row.bib in ran:
                continue
            if i.result_value is not None or i.status or i.attempts:
                print(f"  ! {ev.short_label} забег {run.heat}: № {i.entry_row.bib} {i.athlete.full_name} — есть результат, оставил")
                continue
            print(f"  убран: {ev.short_label} забег {run.heat}: № {i.entry_row.bib} {i.athlete.full_name}")
            row = i.entry_row
            i.delete()
            if not HeatEntry.objects.filter(entry_row=row).exists():
                open_start.remove_participant(row)
            touched.add(ev)
    for ev in touched:
        results_apply.recompute_event(ev)
    print("видов изменено:", len(touched))
    if DRY:
        transaction.set_rollback(True)
        print("ПРОБНЫЙ ПРОГОН: ничего не записано")
