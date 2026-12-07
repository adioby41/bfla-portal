# Выгрузка для анализа «как попадают в НК и кого исключить» (только чтение): места в рейтинге РБ по видам
# за сезоны 2021–2026 (СБ, взрослые снаряды, без попутного ветра >2) для всех, кто был в составах, и топ-5 видов вне составов.
import base64
import gzip
import json
from collections import defaultdict

from apps.athletes.models import Athlete, NationalTeamEntry, SeasonBest
from apps.athletes.services.wa_points import best_points

DRY = True
ids = set(NationalTeamEntry.objects.values_list("athlete_id", flat=True))
groups = defaultdict(list)
qs = (SeasonBest.objects.filter(season__gte=2021, season__lte=2026, implement="", value__isnull=False)
      .select_related("discipline", "athlete").only("result", "value", "wind", "date", "season", "implement", "competition",
                                                     "discipline__code", "discipline__unit", "discipline__group", "discipline__name",
                                                     "athlete__sex", "athlete__birth_date", "athlete__last_name",
                                                     "athlete__first_name", "athlete__region_id", "athlete__left_on",
                                                     "athlete__status"))
for sb in qs.iterator(chunk_size=5000):
    if sb.discipline.group == "relay" or sb.wind_assisted:
        continue
    groups[(sb.discipline.code, sb.athlete.sex, sb.season)].append(sb)
from apps.accounts.models import Region  # noqa: E402
regs = dict(Region.objects.values_list("pk", "name"))
ranks, outside = [], []
for (code, sex, season), lst in groups.items():
    low = lst[0].discipline.unit == "time"
    lst.sort(key=lambda s: s.value if low else -s.value)
    n = len(lst)
    for i, sb in enumerate(lst, 1):
        a = sb.athlete
        if a.pk in ids:
            ranks.append([a.pk, season, code, sb.result, i, n, best_points(sb, a), sb.competition[:60], sb.date.isoformat()])
        elif i <= 5 and season >= 2024 and a.status != "guest" and not a.left_on:
            outside.append([a.pk, f"{a.last_name} {a.first_name}", a.birth_date.isoformat(), regs.get(a.region_id, ""),
                            season, code, sb.discipline.name, sb.result, i, n, best_points(sb, a)])
data = dict(ranks=ranks, outside=outside)
blob = base64.b64encode(gzip.compress(json.dumps(data, ensure_ascii=False).encode())).decode()
print("BEGIN_DUMP")
for i in range(0, len(blob), 4000):
    print(blob[i:i + 4000])
print("END_DUMP")
print("размер", len(blob), "строк рейтинга", len(ranks), "вне составов", len(outside))
