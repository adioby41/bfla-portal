# Граборенко Максим: финал 60 м 07.01.2026, Мемориал Яламова (Екатеринбург), 6.69 — был только забег 6.73 (Дима, 21.12.2026)
from datetime import date
from decimal import Decimal

from django.db import transaction

from apps.athletes.models import Athlete, ProtocolResult
from apps.athletes.services.protocol_results import rebuild_bests

DRY = True
DAY = date(2026, 1, 7)

with transaction.atomic():
    people = list(Athlete.objects.filter(last_name__iexact="Граборенко", first_name__istartswith="Макс", birth_date__year=1998))
    print("найдено:", [(a.pk, a.full_name, a.birth_date) for a in people])
    assert len(people) == 1
    a = people[0]
    rows = list(ProtocolResult.objects.filter(athlete=a, date__range=(date(2026, 1, 1), date(2026, 2, 28)))
                .select_related("discipline").order_by("date"))
    for r in rows:
        print(" ", r.pk, r.date, r.discipline.code, r.result, r.round, r.place, r.competition, r.source,
              r.archive_competition_id)
    heat = [r for r in rows if r.date == DAY and r.discipline.code.startswith("run-60")]
    assert len(heat) == 1, heat
    h = heat[0]
    if any(r.value == Decimal("6.69") for r in rows if r.date == DAY):
        print("финал 6.69 уже есть")
    else:
        if not h.round:
            h.round = "забеги"
            h.save(update_fields=["round"])
        f = ProtocolResult.objects.create(
            athlete=a, discipline=h.discipline, result="6.69", value=Decimal("6.69"), date=DAY,
            competition=h.competition, event_label=h.event_label, round="финал", place=None,
            implement=h.implement, source=h.source, archive_competition=h.archive_competition)
        print("добавлен финал:", f.pk, f.result, f.round)
        if h.archive_competition_id:
            ac = h.archive_competition
            ac.results = ProtocolResult.objects.filter(archive_competition=ac).count()
            ac.save(update_fields=["results"])
    print("ЛР/СБ:", dict(rebuild_bests(athlete_ids=[a.pk])))
    for b in a.personalbests.filter(discipline__code__startswith="run-60"):
        print("  ЛР", b.discipline.code, b.result)
    for b in a.seasonbests.filter(discipline__code__startswith="run-60"):
        print("  СБ", b.season, b.discipline.code, b.result)
    if DRY:
        transaction.set_rollback(True)
        print("ПРОБНЫЙ ПРОГОН: ничего не записано")
