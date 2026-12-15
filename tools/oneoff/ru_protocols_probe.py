# Разведка: как в архиве записаны российские протоколы и нет ли уже наших пяти стартов. Только чтение.
from collections import Counter
from django.db.models import Count, Min, Max
from apps.athletes.models import ProtocolResult, ArchiveCompetition, Athlete

DRY = True

qs = ProtocolResult.objects.filter(source__icontains="в России")
print("строк 'в России':", qs.count())
for row in qs.values("source", "competition").annotate(n=Count("id"), d1=Min("date"), d2=Max("date")).order_by("d1")[:400]:
    print("SRC", row["d1"], row["d2"], row["n"], "|", row["source"], "|", row["competition"])
for kw in ["ЦСКА", "МГФСО", "Матчев", "матчев", "СШОР", "ЗСС", "Зимн", "зимн", "Москв", "Смоленск", "Брянск", "Россия", "России"]:
    for row in ProtocolResult.objects.filter(competition__icontains=kw).values("competition", "source").annotate(n=Count("id"), d1=Min("date")).order_by("d1")[:60]:
        print("KW", kw, row["d1"], row["n"], "|", row["competition"], "|", row["source"])
for c in ArchiveCompetition.objects.filter(sources__icontains="в России").order_by("start_date")[:300]:
    print("AC", c.pk, c.start_date, c.end_date, c.level, c.indoor, c.city, c.country if hasattr(c, "country") else "", "|", c.name)
print([f.name for f in ArchiveCompetition._meta.fields])
print([f.name for f in Athlete._meta.fields])
print(Counter(Athlete.objects.values_list("status", flat=True)))
