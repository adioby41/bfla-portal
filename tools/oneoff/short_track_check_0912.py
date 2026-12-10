"""Только чтение: названия видов шорт-трека и беговые виды по кругу в залах без пометки шорт-трек."""
DRY = True
from collections import Counter

from apps.athletes.models import ProtocolResult
from apps.competitions.models import Discipline

for d in Discipline.objects.order_by("group", "sort_order"):
    if d.short_track or d.code.endswith("-sh") or d.code in ("run-60", "hurdles-60") or "манеж" in d.name.lower() or "шорт" in d.name.lower():
        print("D\t%s\t%s\t%s\tsh=%s" % (d.code, d.name, d.short_name, d.short_track))
TRACK = ("run", "walk", "steeple", "relay")
cnt = Counter()
for code, grp, dist, n in (ProtocolResult.objects.filter(archive_competition__indoor=True, discipline__short_track=False)
                           .values_list("discipline__code", "discipline__group", "discipline__distance_m", "discipline__name")):
    if grp in TRACK and code not in ("run-60", "run-50", "run-30") and (dist or 0) > 60:
        cnt[(code, n)] += 1
for (code, n), v in cnt.most_common():
    print("IN\t%s\t%s\t%d" % (code, n, v))
cnt2 = Counter(ProtocolResult.objects.filter(archive_competition__indoor=False, discipline__short_track=True)
               .values_list("discipline__code", flat=True))
for code, v in cnt2.most_common():
    print("OUT\t%s\t%d" % (code, v))
print("DRY: только чтение")
