"""Сколько пустых 1–3 мест во вкладке «Чемпионаты РБ» (2010+), по клеткам (только чтение)."""
DRY = True
from apps.analytics import services as s
from apps.analytics.views import ALLTIME_M, ALLTIME_F, INDOOR_M, INDOOR_F
from apps.competitions.models import Discipline

tot = {False: 0, True: 0}
for sex, lists in (("M", (ALLTIME_M, INDOOR_M)), ("F", (ALLTIME_F, INDOOR_F))):
    for indoor, codes in ((False, lists[0]), (True, lists[1])):
        for code, _ in codes:
            d = Discipline.objects.filter(code=code).first()
            if not d:
                continue
            ch = s.championships.__wrapped__(d.pk, sex, indoor)
            for r in ch["rows"]:
                g = [p for p, c in zip(s.CHAMP_PLACES, r["cells"]) if c is None and p <= 3]
                if g and r["year"] >= 2010:
                    tot[indoor] += len(g)
                    print(f"ПУСТО {'зал' if indoor else 'ст'} {code} {sex} {r['year']} {g}")
print("ИТОГО стадион", tot[False], "зал", tot[True])
