# Выгрузка для анализа составов НК (только чтение): составы, карточки, сезоны (витрина AthleteSeason), достижения,
# лучшие не из составов. Печатает gzip+base64 JSON между метками.
import base64
import gzip
import json
from collections import Counter

from apps.analytics.models import AthleteSeason
from apps.athletes.models import Achievement, Athlete, NationalTeamEntry

DRY = True
nk = list(NationalTeamEntry.objects.values_list("athlete_id", "year", "section"))
ids = {a for a, _, _ in nk}
ath = {}
for a in Athlete.objects.filter(pk__in=ids).select_related("region", "school").prefetch_related("current_coaches", "coaches"):
    co = list(a.current_coaches.all()) or list(a.coaches.all())
    ath[a.pk] = dict(n=f"{a.last_name} {a.first_name}", sex=a.sex, dob=a.birth_date.isoformat(),
                     reg=a.region.name if a.region_id else "", sch=a.school.name if a.school_id else "",
                     co=[f"{c.last_name} {c.first_name[:1]}." for c in co], left=a.left_on.isoformat() if a.left_on else "",
                     st=a.status, rank=a.rank)
seasons = list(AthleteSeason.objects.filter(athlete_id__in=ids).values_list(
    "athlete_id", "season", "age", "starts", "best_wa", "best_discipline__code", "wa_change", "pb_improved"))
ach = list(Achievement.objects.filter(athlete_id__in=ids).values_list("athlete_id", "category", "date", "place", "discipline_name"))
ach = [(a, c, d.isoformat() if d else "", p, dn) for a, c, d, p, dn in ach]
# лучшие НЕ из составов следующего года: по сезону топ-400 по очкам WA
outside = []
for season in range(2019, 2027):
    q = (AthleteSeason.objects.filter(season=season, best_wa__isnull=False).exclude(athlete_id__in=ids)
         .order_by("-best_wa").values_list("athlete_id", "season", "age", "sex", "best_wa", "best_discipline__code",
                                           "athlete__region__name", "athlete__last_name", "athlete__first_name",
                                           "athlete__left_on", "athlete__status")[:400])
    outside += [list(r[:9]) + [bool(r[9]), r[10]] for r in q]
# распределение всей базы: возраст × пол × сезон по очкам (для процентилей)
allpct = {}
for season in range(2019, 2027):
    for sex in "MF":
        for age in range(13, 36):
            v = list(AthleteSeason.objects.filter(season=season, sex=sex, age=age, best_wa__isnull=False)
                     .values_list("best_wa", flat=True))
            if v:
                v.sort()
                allpct[f"{season}|{sex}|{age}"] = [len(v)] + [v[int(len(v) * q / 20)] for q in range(1, 20)]
regions_all = Counter(Athlete.objects.filter(status="active").values_list("region__name", flat=True))
data = dict(nk=nk, ath=ath, seasons=seasons, ach=ach, outside=outside, pct=allpct, regions=regions_all)
blob = base64.b64encode(gzip.compress(json.dumps(data, ensure_ascii=False).encode())).decode()
print("BEGIN_DUMP")
for i in range(0, len(blob), 4000):
    print(blob[i:i + 4000])
print("END_DUMP")
print("размер", len(blob), "людей", len(ath), "сезонов", len(seasons), "достижений", len(ach))
