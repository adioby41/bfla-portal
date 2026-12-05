# Новая карточка Древс Мария 11.02.2011 (Гродненская) по просьбе Димы и её результаты ПРБ 2011-2012 (Брест, 17.06 и 16.06.2026).
# Древс Дарья #47350 с той же датой — отдельный человек (сестра), её не трогаем.
from datetime import date
from decimal import Decimal
from django.db import transaction
from apps.accounts.models import Region
from apps.athletes.models import Athlete, ArchiveCompetition, ProtocolResult
from apps.athletes.services import protocol_results as pr
from apps.competitions.models import Discipline

DRY = True
SRC = "2026__июнь__ПРБ 15-16.06.2026.pdf"
COMP = "Открытое первенство Республики Беларусь (юноши, девушки 2011-2012 гг.р.)"

with transaction.atomic():
    sister = Athlete.objects.get(pk=47350)
    print("сестра:", sister.pk, sister.last_name, sister.first_name, sister.birth_date, sister.region, sister.citizenship_id)
    if Athlete.objects.filter(last_name="Древс", first_name="Мария", birth_date=date(2011, 2, 11)).exists():
        raise SystemExit("уже есть")
    a = Athlete.objects.create(last_name="Древс", first_name="Мария", sex="F", birth_date=date(2011, 2, 11),
                               citizenship_id=sister.citizenship_id, region=Region.objects.get(name="Гродненская"),
                               status=Athlete.Status.ACTIVE)
    print("создана карточка", a.pk, a)
    for code, res, val, day, rnd, place, label in [
            ("run-200", "28.95", "28.95", date(2026, 6, 17), "забеги", 29, "200 метров. Девушки"),
            ("run-400", "1:04.37", "64.37", date(2026, 6, 16), "", 19, "400 метров. Девушки")]:
        r = ProtocolResult.objects.create(athlete=a, discipline=Discipline.objects.get(code=code), result=res,
                                          value=Decimal(val), wind=None, date=day, competition=COMP, event_label=label,
                                          round=rnd, implement="", place=place, source=SRC, archive_competition_id=45)
        print("результат", r.pk, code, res, day)
    arch = ArchiveCompetition.objects.get(pk=45)
    qs = ProtocolResult.objects.filter(source=SRC)
    arch.results, arch.athletes = qs.count(), qs.values("athlete_id").distinct().count()
    arch.save(update_fields=["results", "athletes"])
    print("справочник:", arch.results, arch.athletes)
    print("ЛР/СБ:", dict(pr.rebuild_bests(athlete_ids=[a.pk])))
    if DRY:
        transaction.set_rollback(True); print("ПРОБНЫЙ ПРОГОН: откат")
    else:
        print("ЗАПИСАНО")
