# Только чтение: есть ли в базе Открытое первенство РБ (2011-2012 г.р.), Брест, 16-17.06.2026
from collections import Counter
from datetime import date
from django.db.models import Q
from apps.athletes.models import Athlete, ArchiveCompetition, ProtocolResult
from apps.competitions.models import Competition

DRY = True

d1, d2 = date(2026, 6, 10), date(2026, 6, 22)
qs = ProtocolResult.objects.filter(date__range=(d1, d2))
print("ProtocolResult 10-22.06.2026:", qs.count())
for row in qs.values_list("competition", "source").annotate().distinct()[:0]:
    pass
c = Counter(qs.values_list("competition", "source"))
for (comp, src), n in c.most_common(40):
    print(n, "|", comp, "|", src)
print("\nArchiveCompetition 2026-06:")
for a in ArchiveCompetition.objects.filter(start_date__range=(d1, d2)):
    print(a.pk, a.name, a.start_date, a.end_date, a.city, a.level, a.results)
print("\nCompetition (портал) 06.2026:")
for cpt in Competition.objects.filter(Q(start_date__range=(d1, d2)) | Q(end_date__range=(d1, d2))):
    print(cpt.pk, cpt, cpt.start_date)
print("\nНазвания первенства РБ прошлых лет:")
for comp, n in Counter(ProtocolResult.objects.filter(competition__icontains="первенство республики беларусь").values_list("competition", flat=True)).most_common(30):
    print(n, comp)
for name in ArchiveCompetition.objects.filter(name__icontains="первенство").values_list("name", "start_date", "city", "level", "indoor", "sources")[:60]:
    print("АРХ", name)
print("\nОбразцы спортсменов:")
for last, first, dob in [("Дроздов", "Артем", "2011-10-19"), ("Гундилович", "Глеб", "2012-01-22"), ("Пинчук", "Ярослав", "2012-11-29"), ("Ярмолюк", "Екатерина", "2012-02-23")]:
    for a in Athlete.objects.filter(last_name__iexact=last, first_name__iregex=first.replace("е", "[её]")):
        rs = ProtocolResult.objects.filter(athlete=a, date__year=2026).order_by("date")
        print(a.pk, a, a.birth_date, "| 2026:", [(r.date.isoformat(), r.discipline.code, r.result, r.competition[:40]) for r in rs])
print("\nисточники ProtocolResult (последние по дате):")
for s, n in Counter(ProtocolResult.objects.filter(date__year=2026).values_list("source", flat=True)).most_common(80):
    print(n, s)
