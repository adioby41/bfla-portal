# Рождественские старты (№27), 21.12.2026, Дима: «у женщин убери кто не участвовал во втором забеге и 3 забега
# вообще не было». 60 м Ж: из забега 2 убираем всех без времени/статуса в фотофинише, забег 3 удаляем целиком
# (его участники без результата убираются из вида, если их нет в других забегах).
from django.db import transaction

from apps.competitions.models import Competition
from apps.entries.services import open_start
from apps.lynx.models import LiveRun
from apps.protocols.models import Heat, HeatEntry
from apps.protocols.services import results_apply

DRY = True
c = Competition.objects.get(pk=27)
ev = c.events.get(sex="F", discipline__group="run", discipline__distance_m=60)
for h in ev.heats.order_by("round", "number"):
    print(h, [(i.entry_row.bib, i.athlete.last_name, i.result or i.status) for i in h.entries.select_related("entry_row", "athlete")])
run2 = LiveRun.objects.get(competition=c, event=ev, heat=2)
ran = {r["bib"] for r in run2.rows if r.get("bib") and (r.get("time") or r.get("status"))}
print("в фотофинише забега 2:", sorted(ran))


def drop(i):
    if i.result_value is not None or i.status or i.attempts:
        print(f"  ! № {i.entry_row.bib} {i.athlete.full_name}: есть результат, оставил")
        return False
    row = i.entry_row
    i.delete()
    if not HeatEntry.objects.filter(entry_row=row).exists():
        open_start.remove_participant(row)
    print(f"  убран: {i.heat} № {row.bib} {i.athlete.full_name}")
    return True


with transaction.atomic():
    for i in HeatEntry.objects.filter(heat__event=ev, heat__number=2).select_related("entry_row", "athlete", "heat"):
        if i.entry_row.bib not in ran:
            drop(i)
    for h in Heat.objects.filter(event=ev, number__gte=3):
        if all(drop(i) for i in list(h.entries.select_related("entry_row", "athlete", "heat"))):
            print("  удалён забег:", h)
            h.delete()
    results_apply.recompute_event(ev)
    for h in ev.heats.order_by("round", "number"):
        print("стало:", h, [(i.entry_row.bib, i.athlete.last_name, i.result or i.status) for i in h.entries.select_related("entry_row", "athlete")])
    if DRY:
        transaction.set_rollback(True)
        print("ПРОБНЫЙ ПРОГОН: ничего не записано")
