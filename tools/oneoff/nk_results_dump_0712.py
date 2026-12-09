# Выгрузка (только чтение): все результаты 2022–2026 людей из НК 2026–2027 — соревнование, дата, вид, результат, место, раунд.
import base64
import gzip
import json

from apps.athletes.models import NationalTeamEntry, ProtocolResult

DRY = True
ids = set(NationalTeamEntry.objects.filter(year__in=[2026, 2027], section__startswith="Национальная")
          .values_list("athlete_id", flat=True))
rows = list(ProtocolResult.objects.filter(athlete_id__in=ids, date__year__gte=2022)
            .values_list("athlete_id", "date", "discipline__code", "result", "place", "round", "competition", "wind"))
rows = [[a, d.isoformat(), c, r, p, rd, comp[:90], float(w) if w is not None else None] for a, d, c, r, p, rd, comp, w in rows]
blob = base64.b64encode(gzip.compress(json.dumps(rows, ensure_ascii=False).encode())).decode()
print("BEGIN_DUMP")
for i in range(0, len(blob), 4000):
    print(blob[i:i + 4000])
print("END_DUMP")
print("людей", len(ids), "результатов", len(rows))
