# Список файлов протоколов в базе со счётчиками (только чтение) — для сверки с папкой Димы.
from django.db.models import Count, Max, Min

from apps.athletes.models import ArchiveCompetition, ProtocolResult

DRY = True
print("SOURCES_BEGIN")
for s in (ProtocolResult.objects.exclude(source__in=("WA", "EA")).exclude(source__startswith="portal:")
          .values("source").annotate(n=Count("pk"), d1=Min("date"), d2=Max("date"), a=Max("archive_competition"))
          .order_by("source")):
    print(f"S\t{s['source']}\t{s['n']}\t{s['d1']}\t{s['a']}")
for a in ArchiveCompetition.objects.all():
    print(f"A\t{a.pk}\t{a.results}\t{a.sources.replace(chr(10), '|')}")
print("SOURCES_END")
