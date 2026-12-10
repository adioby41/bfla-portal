"""Только чтение: результаты, где спортсмену меньше 6 лет на дату старта (витрина аналитики падает на возрасте < 0)."""
DRY = True
from collections import Counter

from apps.athletes.models import ProtocolResult

bad = Counter()
for pk, a, d, b, src, comp, res, code in (ProtocolResult.objects.exclude(athlete__birth_date=None)
        .values_list("pk", "athlete_id", "date", "athlete__birth_date", "source", "competition", "result", "discipline__code")
        .iterator(chunk_size=20000)):
    if d.year - b.year < 6:
        bad[src] += 1
        print("R\t%d\t%d\t%s\t%s\t%s\t%s\t%s\t%s" % (pk, a, d, b, code, res, src[:70], comp[:50]))
for s, n in bad.most_common():
    print("S\t%d\t%s" % (n, s))
print("DRY: только чтение")
