# Только чтение: все соревнования архива и имена соревнований в результатах по файлам — для поиска общих имён.
import json
from django.db.models import Count, Min, Max
from apps.athletes.models import ArchiveCompetition, ProtocolResult

DRY = True

for ac in ArchiveCompetition.objects.order_by("start_date"):
    print("AC", json.dumps([ac.pk, ac.name, str(ac.start_date), str(ac.end_date), ac.level, ac.city, ac.indoor, ac.edited, ac.results, ac.sources], ensure_ascii=False))
for row in (ProtocolResult.objects.values("source", "competition", "archive_competition_id")
            .annotate(n=Count("id"), d1=Min("date"), d2=Max("date")).order_by("source")):
    print("PR", json.dumps([row["source"], row["competition"], row["archive_competition_id"], row["n"], str(row["d1"]), str(row["d2"])], ensure_ascii=False))
