"""Рождественские старты 17-18.12.2025: при загрузке архива пропал вид 1000 м (М и Ж, 37 строк),
из-за этого у Кислюк Дарьи и других нет этого старта. Дозагрузка из PDF протокола (итоговые таблицы).
Привязка: фамилия+имя+полная дата рождения; иначе фамилия+имя+год рождения, если кандидат один (печатается).
"""
DRY = True
import json, datetime as dt
from decimal import Decimal
from django.db import transaction
from apps.athletes.models import Athlete, ProtocolResult, ArchiveCompetition
from apps.competitions.models import Discipline

ROWS = json.loads(r'''[{"sex": "M", "place": 1, "last": "Старостенко", "first": "Вадим", "birth": "03.01.1998", "result": "2:29.59", "value": 149.59, "part": "л"}, {"sex": "M", "place": 2, "last": "Ловчинский", "first": "Вадим", "birth": "13.05.2007", "result": "2:34.11", "value": 154.11, "part": "л"}, {"sex": "M", "place": 3, "last": "Белецкий", "first": "Кирилл", "birth": "12.03.2006", "result": "2:35.54", "value": 155.54, "part": "л"}, {"sex": "M", "place": 4, "last": "Котенев", "first": "Никита", "birth": "21.06.1996", "result": "2:36.46", "value": 156.46, "part": "л"}, {"sex": "M", "place": 5, "last": "Макаревич", "first": "Илья", "birth": "12.08.2006", "result": "2:36.86", "value": 156.86, "part": "л"}, {"sex": "M", "place": 6, "last": "Бык", "first": "Андрей", "birth": "30.11.2004", "result": "2:38.90", "value": 158.9, "part": "л"}, {"sex": "M", "place": 7, "last": "Недабой", "first": "Андрей", "birth": "29.05.1983", "result": "2:40.37", "value": 160.37, "part": "л"}, {"sex": "M", "place": 8, "last": "Ротько", "first": "Дмитрий", "birth": "21.01.2005", "result": "2:41.67", "value": 161.67, "part": "л"}, {"sex": "M", "place": 9, "last": "Исмагулов", "first": "Александр", "birth": "27.11.2007", "result": "2:43.63", "value": 163.63, "part": "л"}, {"sex": "M", "place": 10, "last": "Козлов", "first": "Максим", "birth": "19.02.1992", "result": "2:45.68", "value": 165.68, "part": "л"}, {"sex": "M", "place": 11, "last": "Конколович", "first": "Даниил", "birth": "16.02.2007", "result": "2:48.66", "value": 168.66, "part": "л"}, {"sex": "M", "place": 12, "last": "Марчук", "first": "Егор", "birth": "27.09.2006", "result": "2:50.29", "value": 170.29, "part": "л"}, {"sex": "M", "place": 13, "last": "Лобас", "first": "Арсений", "birth": "31.07.2006", "result": "2:57.63", "value": 177.63, "part": "л"}, {"sex": "M", "place": 14, "last": "Камаш", "first": "Денис", "birth": "05.10.2006", "result": "2:58.28", "value": 178.28, "part": "л"}, {"sex": "M", "place": null, "last": "Катлерчук", "first": "Иван", "birth": "11.02.1990", "result": "DNF", "value": null, "part": "л"}, {"sex": "M", "place": null, "last": "Лабкович", "first": "Иван", "birth": "16.07.2007", "result": "DNS", "value": null, "part": "л"}, {"sex": "M", "place": null, "last": "Ребзуев", "first": "Артем", "birth": "02.02.2003", "result": "DNS", "value": null, "part": "л"}, {"sex": "M", "place": null, "last": "Викентьев", "first": "Фёдор", "birth": "23.03.2009", "result": "2:40.57", "value": 160.57, "part": "в/к"}, {"sex": "M", "place": null, "last": "Петрученик", "first": "Артем", "birth": "04.08.2008", "result": "2:41.44", "value": 161.44, "part": "в/к"}, {"sex": "M", "place": null, "last": "Веретенников", "first": "Марат", "birth": "15.04.2008", "result": "2:42.31", "value": 162.31, "part": "в/к"}, {"sex": "M", "place": null, "last": "Ковалев", "first": "Даниил", "birth": "25.02.2008", "result": "2:45.96", "value": 165.96, "part": "в/к"}, {"sex": "M", "place": null, "last": "Лагошный", "first": "Глеб", "birth": "28.05.2011", "result": "3:28.81", "value": 208.81, "part": "в/к"}, {"sex": "F", "place": 1, "last": "Кислюк", "first": "Дарья", "birth": "06.04.2006", "result": "2:52.27", "value": 172.27, "part": "л"}, {"sex": "F", "place": 2, "last": "Суходольская", "first": "Анна", "birth": "11.08.1997", "result": "2:58.17", "value": 178.17, "part": "л"}, {"sex": "F", "place": 3, "last": "Германюк", "first": "Лия", "birth": "17.04.2007", "result": "3:00.52", "value": 180.52, "part": "л"}, {"sex": "F", "place": 4, "last": "Кривецкая", "first": "Софья", "birth": "29.11.2001", "result": "3:10.96", "value": 190.96, "part": "л"}, {"sex": "F", "place": 5, "last": "Степанушко", "first": "Надежда", "birth": "14.11.2007", "result": "3:14.92", "value": 194.92, "part": "л"}, {"sex": "F", "place": 6, "last": "Милованова", "first": "Анастасия", "birth": "23.11.2007", "result": "3:15.17", "value": 195.17, "part": "л"}, {"sex": "F", "place": 7, "last": "Потапенко", "first": "Карина", "birth": "09.11.2006", "result": "3:22.23", "value": 202.23, "part": "л"}, {"sex": "F", "place": 8, "last": "Грак", "first": "Дарья", "birth": "04.10.2003", "result": "3:27.41", "value": 207.41, "part": "л"}, {"sex": "F", "place": null, "last": "Криворот", "first": "Милана", "birth": "26.08.2008", "result": "2:53.77", "value": 173.77, "part": "в/к"}, {"sex": "F", "place": null, "last": "Костюк", "first": "Виолетта", "birth": "21.04.2008", "result": "3:02.07", "value": 182.07, "part": "в/к"}, {"sex": "F", "place": null, "last": "Шулякова", "first": "Александра", "birth": "15.05.2008", "result": "3:03.75", "value": 183.75, "part": "в/к"}, {"sex": "F", "place": null, "last": "Маркиянова", "first": "Дарья", "birth": "05.03.2008", "result": "3:07.25", "value": 187.25, "part": "в/к"}, {"sex": "F", "place": null, "last": "Абраменко", "first": "Александра", "birth": "04.03.2008", "result": "3:11.42", "value": 191.42, "part": "в/к"}, {"sex": "F", "place": null, "last": "Малявко", "first": "Валерия", "birth": "27.03.2009", "result": "3:18.47", "value": 198.47, "part": "в/к"}, {"sex": "F", "place": null, "last": "Никулина", "first": "Варвара", "birth": "18.01.2008", "result": "3:18.55", "value": 198.55, "part": "в/к"}]''')
SRC = "2025__декабрь__Рождественские старты_2025.pdf"
DAY = dt.date(2025, 12, 18)
LABEL = {"M": "1000 метров. Мужчины | Рек. РБ 2:19.01", "F": "1000 метров. Женщины | Рек. РБ 2.35,89"}

def norm(s):
    return s.replace("ё", "е").replace("Ё", "Е").strip().lower()

ac = ArchiveCompetition.objects.get(pk=171)
disc = Discipline.objects.get(code="run-1000-sh")
sample = ProtocolResult.objects.filter(source=SRC).first()
print("SAMPLE", sample.competition, "| round=%r" % sample.round, sample.archive_competition_id)
created, skipped, ids = 0, [], set()
with transaction.atomic():
    for r in ROWS:
        bd = dt.datetime.strptime(r["birth"], "%d.%m.%Y").date()
        cand = [a for a in Athlete.objects.filter(sex=r["sex"], birth_date__year=bd.year)
                if norm(a.last_name) == norm(r["last"]) and norm(a.first_name) == norm(r["first"])]
        exact = [a for a in cand if a.birth_date == bd]
        if exact:
            a, how = exact[0], "дата"
        elif len(cand) == 1:
            a, how = cand[0], "ГОД (в базе %s)" % cand[0].birth_date
        else:
            skipped.append((r["last"], r["first"], r["birth"], r["result"], len(cand)))
            continue
        obj, new = ProtocolResult.objects.get_or_create(
            athlete=a, discipline=disc, date=DAY, result=r["result"], round=sample.round,
            defaults=dict(value=Decimal(str(r["value"])) if r["value"] is not None else None,
                          competition=sample.competition, event_label=LABEL[r["sex"]], place=r["place"],
                          source=SRC, archive_competition=ac))
        created += new; ids.add(a.pk)
        print("ADD" if new else "EXISTS", a.pk, r["last"], r["first"], r["birth"], how, r["result"], r["place"], r["part"])
    for s in skipped: print("SKIP нет карточки / неоднозначно", s)
    ac.results = ProtocolResult.objects.filter(archive_competition=ac).count()
    ac.athletes = ProtocolResult.objects.filter(archive_competition=ac).values("athlete").distinct().count()
    ac.save(update_fields=["results", "athletes"])
    print("CREATED", created, "SKIPPED", len(skipped), "AC results", ac.results, "athletes", ac.athletes)
    from apps.athletes.services.protocol_results import rebuild_bests
    print("BESTS", rebuild_bests(ids))
    kis = Athlete.objects.get(pk=213)
    print("KISLYUK", list(ProtocolResult.objects.filter(athlete=kis, date__year=2025, date__month=12).values_list("discipline__code", "result", "place", "competition")))
    print("KISLYUK SB/PB 1000 sh", list(kis.personalbests.filter(discipline=disc).values_list("result", "date")), list(kis.seasonbests.filter(discipline=disc).values_list("result", "date")))
    if DRY:
        transaction.set_rollback(True)
        print("DRY: откат")
if not DRY:
    from apps.analytics import mart
    print("MART", mart.build())
