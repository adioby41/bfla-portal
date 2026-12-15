# Рождественские старты 2025: Антохин Роман в протоколе с д.р. 19.06.2007, в базе и в составе НК — 18.06.2007 (#65).
# Привязываем его 60 м (забег 6.95, финал 6.84, 1 место) к карточке #65.
from datetime import date
from decimal import Decimal
from django.db import transaction
from apps.athletes.models import Athlete, ArchiveCompetition, Discipline, ProtocolResult
from apps.athletes.services import protocol_results as pr

DRY = True
SRC = "2025__декабрь__Рождественские старты_2025.pdf"
COMP = 'Открытые республиканские соревнования "Рождественские старты"'
with transaction.atomic():
    a = Athlete.objects.get(pk=65)
    assert (a.last_name, a.first_name, a.birth_date) == ("Антохин", "Роман", date(2007, 6, 18)), a
    d = Discipline.objects.get(code="run-60")
    arch = ArchiveCompetition.objects.get(pk=171)
    for res, rnd, place in (("6.95", "забеги", None), ("6.84", "финал", 1)):
        if ProtocolResult.objects.filter(athlete=a, discipline=d, date=date(2025, 12, 18), result=res).exists():
            print("уже есть", res); continue
        ProtocolResult.objects.create(athlete=a, discipline=d, result=res, value=Decimal(res), date=date(2025, 12, 18),
                                      competition=COMP, event_label="60 метров. Мужчины", round=rnd, place=place,
                                      implement="", source=SRC, archive_competition=arch)
        print("добавлено", res, rnd)
    rows = ProtocolResult.objects.filter(source=SRC)
    arch.results, arch.athletes = rows.count(), rows.values("athlete_id").distinct().count()
    arch.save(update_fields=["results", "athletes"])
    print("ЛР/СБ:", dict(pr.rebuild_bests(athlete_ids={65})))
    for r in ProtocolResult.objects.filter(athlete=a, discipline=d).order_by("-date")[:5]:
        print(r.date, r.result, r.round, r.competition[:50])
    if DRY:
        transaction.set_rollback(True); print("ПРОБНЫЙ ПРОГОН: откат")
    else:
        print("ЗАПИСАНО")
