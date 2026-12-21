# Рождественские старты (№27), 21.12.2026: секретарь переставил стартовые в FinishLynx в последний момент.
# Состав забегов на портале берём по номерам из пришедших забегов Lynx (LiveRun): спортсмен с этим № переносится
# в забег и на дорожку из Lynx (если не заявлен в виде — добавляется). Кого нет ни в одном забеге Lynx — только в отчёт.
from django.db import transaction

from apps.competitions.models import Competition
from apps.entries.models import EntryRow
from apps.entries.services import open_start
from apps.lynx.models import LiveRun
from apps.protocols.models import HeatEntry
from apps.protocols.services import results_apply

DRY = True
c = Competition.objects.get(pk=27)
by_bib = {}
for row in EntryRow.entered(c).filter(bib__isnull=False).select_related("athlete"):
    by_bib.setdefault(row.bib, row.athlete)

with transaction.atomic():
    touched = set()
    seen = {}
    for run in LiveRun.objects.filter(competition=c, event__isnull=False).select_related("event__discipline"):
        ev = run.event
        if ev.discipline.group not in ("run", "hurdles", "steeple", "walk"):
            continue
        heat_items = {i.entry_row.bib: i for i in HeatEntry.objects.filter(heat__event=ev, heat__round=run.round,
                                                                          heat__number=run.heat).select_related("entry_row")}
        for r in run.rows:
            bib = r.get("bib")
            if not bib:
                continue
            seen.setdefault(ev.pk, set()).add(bib)
            lane = r.get("lane") or None
            item = heat_items.get(bib)
            if item is not None and (not lane or item.position == lane):
                continue
            athlete = by_bib.get(bib)
            if athlete is None:
                print(f"  ! {ev.short_label} забег {run.heat}: № {bib} нет в соревновании ({r.get('name')})")
                continue
            try:
                open_start.add_participant(ev, athlete, heat=run.heat, lane=lane, round_no=run.round)
            except open_start.ParticipantError as e:
                print(f"  ! {ev.short_label} забег {run.heat}: № {bib} {e}")
                continue
            print(f"  {ev.short_label}: № {bib} {athlete.full_name} → забег {run.heat}, дор. {lane or '—'}")
            touched.add(ev)
    for ev in touched:
        results_apply.recompute_event(ev)
    # кто на портале в забегах, но ни в одном забеге Lynx этого вида
    for ev_pk, bibs in seen.items():
        for i in HeatEntry.objects.filter(heat__event_id=ev_pk).select_related("entry_row", "athlete", "heat"):
            if i.entry_row.bib not in bibs:
                print(f"  ? нет в Lynx: {i.heat} № {i.entry_row.bib} {i.athlete.full_name} {i.result or i.status}")
    print("видов изменено:", len(touched))
    if DRY:
        transaction.set_rollback(True)
        print("ПРОБНЫЙ ПРОГОН: ничего не записано")
