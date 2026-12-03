# Только чтение: есть ли на портале Кулаковский 2026 (Могилёв) и Беленький 2026 (Витебск), и как их грузили раньше.
from django.db.models import Count, Min, Max
from apps.athletes.models import ArchiveCompetition, ProtocolResult
from apps.competitions.models import Competition

DRY = True

for pat in ("Кулаковск", "Беленьк", "Вилькицк"):
    print("=== ", pat)
    for c in Competition.objects.filter(name__icontains=pat):
        print("COMP", c.pk, c.name, c.start_date, c.end_date, c.city)
    for a in ArchiveCompetition.objects.filter(name__icontains=pat).order_by("start_date"):
        print("ARCH", a.pk, a.start_date, a.end_date, a.level, a.indoor, a.city, a.results, a.athletes, "|", a.name, "|", a.sources.replace("\n", " ; "))
    for row in (ProtocolResult.objects.filter(competition__icontains=pat, date__year__gte=2025)
                .values("source", "competition").annotate(n=Count("id"), d1=Min("date"), d2=Max("date"))):
        print("PR", row)
print("TOTAL PR", ProtocolResult.objects.count(), "last", ProtocolResult.objects.order_by("-created_at").values_list("created_at", "source")[:5])
print("SOURCES 2025-26")
for row in (ProtocolResult.objects.filter(date__gte="2025-10-01").values("source").annotate(n=Count("id"), d=Min("date")).order_by("d")):
    print("  ", row["d"], row["n"], row["source"])
