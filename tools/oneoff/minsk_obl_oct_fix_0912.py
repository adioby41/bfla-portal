"""Первенство Минской обл. «по бегам и метаниям» 02.10.2025 (2010–2011 г.р., #206) — манеж, как и остальные октябрьские
(Дима 09.12.2026). Отметка «зал», круговые виды -> шорт-трек. DRY = True: только печать."""
DRY = True
from collections import Counter

from django.db import transaction

from apps.athletes.models import ArchiveCompetition, ProtocolResult
from apps.athletes.services import protocol_results as pr
from apps.competitions.models import Discipline

disc = {d.code: d for d in Discipline.objects.all()}
with transaction.atomic():
    for c in ArchiveCompetition.objects.filter(name__icontains="бегам и метаниям", start_date__month=10).order_by("start_date"):
        rows = list(ProtocolResult.objects.filter(archive_competition=c).select_related("discipline"))
        codes = Counter(r.discipline.code for r in rows)
        print("C\t#%d\t%s\t%s\t%s\t%s" % (c.pk, c.start_date, "зал" if c.indoor else "стадион", dict(codes), c.name[:80]))
        if c.indoor:
            continue
        moved = dup = 0
        for r in rows:
            d = r.discipline
            if d.group in ("run", "walk", "steeple", "relay") and (d.distance_m or 0) > 100 and d.code + "-sh" in disc:
                new = disc[d.code + "-sh"]
                if ProtocolResult.objects.filter(athlete_id=r.athlete_id, discipline=new, date=r.date, result=r.result, round=r.round).exists():
                    r.delete(); dup += 1
                else:
                    r.discipline = new; r.save(update_fields=["discipline"]); moved += 1
        c.indoor = True; c.edited = True; c.save(update_fields=["indoor", "edited"])
        print("  -> зал, в шорт-трек", moved, "дублей", dup)
        print("  ЛР/СБ:", dict(pr.rebuild_bests({r.athlete_id for r in rows})))
    if DRY:
        transaction.set_rollback(True); print("DRY: ничего не записано")
    else:
        print("ЗАПИСАНО")
if not DRY:  # витрина аналитики (спортсмен × сезон) после всех правок архива за 09.12
    from apps.analytics.mart import build as mart_build
    print("витрина аналитики:", mart_build())
