# Только чтение: ищем соревнование памяти Вилькицкого (Слоним) и любые даты из будущего на портале.
import datetime
from django.db.models import Count, Q, Min, Max
from apps.competitions.models import Competition
from apps.athletes.models import ArchiveCompetition, ProtocolResult, PersonalBest, SeasonBest

DRY = True
today = datetime.date(2026, 12, 3)
q = Q(name__icontains="Вилькиц") | Q(name__icontains="Слоним")
for c in Competition.objects.filter(q | Q(city__icontains="Слоним") | Q(start_date__gt=today)):
    print("COMP", c.pk, c.name, c.start_date, c.end_date, c.city)
for a in ArchiveCompetition.objects.filter(q | Q(city__icontains="Слоним") | Q(start_date__gt=today)):
    print("ARCH", a.pk, a.name, a.start_date, a.end_date, a.city, a.results, "|", a.sources[:300])
pr = ProtocolResult.objects.filter(Q(competition__icontains="Вилькиц") | Q(date__gt=today))
print("PR_COUNT", pr.count())
for row in pr.values("competition", "date", "source").annotate(n=Count("id")).order_by("date")[:50]:
    print("PR", row)
for M in (PersonalBest, SeasonBest):
    qs = M.objects.filter(Q(date__gt=today) | Q(competition__icontains="Вилькиц"))
    print(M.__name__, "COUNT", qs.count())
    for b in qs.select_related("athlete")[:40]:
        print("  ", M.__name__, b.pk, b.athlete, b, b.date, b.competition)
print("ARCH_RANGE", ArchiveCompetition.objects.aggregate(Min("start_date"), Max("start_date")))
