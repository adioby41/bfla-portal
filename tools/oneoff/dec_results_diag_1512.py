# Только чтение: что уже есть в базе по декабрьским протоколам (Снежная рысь, спартакиады, Рождественские 2025), Кислюк
from collections import Counter
from django.db.models import Count, Min, Max, Q
from apps.athletes.models import Athlete, ArchiveCompetition, ProtocolResult
from apps.competitions.models import Competition

DRY = True

pats = ["рысь", "Рождеств", "Спартакиад", "Могилевской области среди ДЮСШ", "ДЮСШ Гомельской", "ДЮСШ Брестской", "СДЮШОР г. Минска", "СДЮШОР г.Минска"]
for p in pats:
    print("\n===", p)
    qs = ProtocolResult.objects.filter(Q(competition__icontains=p) | Q(source__icontains=p))
    for row in qs.values("competition", "source").annotate(n=Count("id"), d1=Min("date"), d2=Max("date")).order_by("d1")[:80]:
        print(row["d1"], row["d2"], row["n"], "|", row["competition"], "|", row["source"])
    for c in ArchiveCompetition.objects.filter(name__icontains=p).order_by("start_date")[:60]:
        print("  АРХИВ", c.pk, c.start_date, c.end_date, c.level, c.city, c.indoor, c.results, "|", c.name, "|", c.sources.replace("\n", " ; ")[:200])
print("\n=== за декабрь 2026 и декабрь 2025 по источникам")
for row in ProtocolResult.objects.filter(Q(date__gte="2026-12-01") | Q(date__range=("2025-12-01", "2025-12-31"))).values("competition", "source").annotate(n=Count("id"), d1=Min("date")).order_by("d1"):
    print(row["d1"], row["n"], "|", row["competition"], "|", row["source"])
print("\n=== соревнования портала с 01.12.2026")
for c in Competition.objects.filter(start_date__gte="2026-11-25").order_by("start_date"):
    print(c.pk, c.start_date, c.end_date, c.name)
print("\n=== Кислюк")
for a in Athlete.objects.filter(Q(last_name__icontains="Кислюк") | Q(former_names__icontains="Кислюк")):
    print("#", a.pk, a.last_name, a.first_name, a.birth_date, a.sex, a.status, "former:", a.former_names)
    for r in ProtocolResult.objects.filter(athlete=a, date__gte="2025-11-01").order_by("date").select_related("discipline"):
        print("   ", r.date, r.discipline.code, r.result, r.round, r.place, "|", r.competition, "|", r.source)
