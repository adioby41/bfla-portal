# Выгрузка для расширенного анализа всех составов НК 2010–2027 (только чтение).
# Составы, карточки (регион, тренеры, учреждение, звание), все сезоны витрины AthleteSeason, достижения,
# основные виды по протоколам, лучшие не из составов по сезонам, процентили всей базы, регионы базы.
import base64
import gzip
import json
from collections import Counter, defaultdict

from django.db.models import Count, Max, Min

from apps.analytics.models import AthleteSeason
from apps.athletes.models import Achievement, Athlete, NationalTeamEntry, ProtocolResult
from apps.competitions.models import Discipline

DRY = True
nk = list(NationalTeamEntry.objects.values_list("athlete_id", "year", "section"))
ids = {a for a, _, _ in nk}
ath = {}
for a in Athlete.objects.filter(pk__in=ids).select_related("region", "school").prefetch_related("current_coaches", "coaches"):
    co = list(a.current_coaches.all()) or list(a.coaches.all())
    ath[a.pk] = dict(n=f"{a.last_name} {a.first_name}", sex=a.sex, dob=a.birth_date.isoformat() if a.birth_date else "",
                     reg=a.region.name if a.region_id else "", sch=a.school.name if a.school_id else "",
                     co=[f"{c.last_name} {c.first_name[:1]}." for c in co], left=a.left_on.isoformat() if a.left_on else "",
                     st=a.status, rank=a.rank)
disc = {d.code: [d.group, d.name] for d in Discipline.objects.all()}
ev = defaultdict(Counter)
for a, c, n in (ProtocolResult.objects.filter(athlete_id__in=ids).values_list("athlete_id", "discipline__code")
                .annotate(n=Count("id"))):
    if c:
        ev[a][c] = n
ev = {a: cnt.most_common(4) for a, cnt in ev.items()}
seasons = list(AthleteSeason.objects.filter(athlete_id__in=ids).values_list(
    "athlete_id", "season", "age", "starts", "best_wa", "best_discipline__code", "wa_change", "pb_improved"))
ach = list(Achievement.objects.filter(athlete_id__in=ids).values_list("athlete_id", "category", "date", "place", "discipline_name"))
ach = [(a, c, d.isoformat() if d else "", p, dn) for a, c, d, p, dn in ach]
rng = AthleteSeason.objects.aggregate(lo=Min("season"), hi=Max("season"))
outside = []
for season in range(rng["lo"] or 2010, (rng["hi"] or 2026) + 1):
    q = (AthleteSeason.objects.filter(season=season, best_wa__isnull=False).exclude(athlete_id__in=ids)
         .order_by("-best_wa").values_list("athlete_id", "season", "age", "sex", "best_wa", "best_discipline__code",
                                           "athlete__region__name", "athlete__last_name", "athlete__first_name",
                                           "athlete__left_on", "athlete__status")[:300])
    outside += [list(r[:9]) + [bool(r[9]), r[10]] for r in q]
allpct = {}
counts = {}
for season in range(rng["lo"] or 2010, (rng["hi"] or 2026) + 1):
    counts[season] = AthleteSeason.objects.filter(season=season).count()
    for sex in "MF":
        for age in range(13, 36):
            v = list(AthleteSeason.objects.filter(season=season, sex=sex, age=age, best_wa__isnull=False)
                     .values_list("best_wa", flat=True))
            if len(v) >= 10:
                v.sort()
                allpct[f"{season}|{sex}|{age}"] = [len(v)] + [v[int(len(v) * q / 20)] for q in range(1, 20)]
regions_all = Counter(Athlete.objects.filter(status="active").values_list("region__name", flat=True))
births = Counter((s, d.year) for s, d in Athlete.objects.exclude(birth_date=None).values_list("sex", "birth_date"))
data = dict(nk=nk, ath=ath, disc=disc, ev=ev, seasons=seasons, ach=ach, outside=outside, pct=allpct,
            regions=regions_all, counts=counts, births=[[s, y, n] for (s, y), n in births.items()])
blob = base64.b64encode(gzip.compress(json.dumps(data, ensure_ascii=False, default=str).encode())).decode()
print("BEGIN_DUMP")
for i in range(0, len(blob), 4000):
    print(blob[i:i + 4000])
print("END_DUMP")
print("размер", len(blob), "людей", len(ath), "сезонов", len(seasons), "сезоны", rng, "достижений", len(ach))
