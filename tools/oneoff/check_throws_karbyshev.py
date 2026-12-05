# Только чтение: виды метаний турнира Карбышева (№6), вес снаряда по группе и по положению, ЛР/СБ тем же снарядом.
from apps.athletes.models import PersonalBest, ProtocolResult, SeasonBest
from apps.athletes.services.protocol_results import ADULT_KG, AGE_KG, _parse_kg
from apps.competitions.models import Competition
from apps.protocols.models import HeatEntry

DRY = True
# положение турнира: (код, пол, группа) → кг
TABLE = {("javelin", "M", "1"): .7, ("javelin", "M", "2"): .6, ("discus", "M", "1"): 1.5, ("discus", "M", "2"): 1.5,
         ("shot-put", "M", "1"): 5, ("shot-put", "M", "2"): 4, ("hammer", "M", "1"): 5, ("hammer", "M", "2"): 4,
         ("javelin", "F", "1"): .5, ("javelin", "F", "2"): .5, ("discus", "F", "1"): 1, ("discus", "F", "2"): 1,
         ("shot-put", "F", "1"): 3, ("shot-put", "F", "2"): 3, ("hammer", "F", "1"): 3, ("hammer", "F", "2"): 3}
c = Competition.objects.get(pk=6)
for g in c.age_groups.all():
    print("GROUP", g.pk, g.category, g.birth_year_from, g.birth_year_to)
for ev in c.events.select_related("discipline", "age_group").order_by("age_group__category", "sex"):
    key = (ev.discipline.code, ev.sex)
    if key not in ADULT_KG:
        continue
    grp = "1" if (ev.age_group.birth_year_from or 0) <= 2011 else "2"
    default = AGE_KG[key].get(ev.age_group.category, ADULT_KG[key])
    need = TABLE[(ev.discipline.code, ev.sex, grp)]
    print("EVENT", ev.pk, ev.age_group.category, f"гр{grp}", ev.sex, ev.discipline.code, "по группе", default, "положение", need,
          "OK" if abs(default - need) < .001 else "НЕ СОВПАДАЕТ")
    ids = set(HeatEntry.objects.filter(heat__event=ev).values_list("athlete_id", flat=True))
    lower = False
    old_pb = {p.athlete_id: p.result for p in PersonalBest.objects.filter(athlete_id__in=ids, discipline=ev.discipline)}
    old_sb = {p.athlete_id: p.result for p in SeasonBest.objects.filter(athlete_id__in=ids, discipline=ev.discipline, season=c.start_date.year)}
    pb, sb, seen = {}, {}, set()
    for r in ProtocolResult.objects.filter(athlete_id__in=ids, discipline=ev.discipline).exclude(value=None).select_related("athlete"):
        seen.add(r.athlete_id)
        if r.date >= c.start_date or abs((_parse_kg(r.implement) or ADULT_KG[key]) - need) > .001:
            continue
        if r.athlete_id not in pb or r.value > pb[r.athlete_id].value:
            pb[r.athlete_id] = r
        if r.date.year == c.start_date.year and (r.athlete_id not in sb or r.value > sb[r.athlete_id].value):
            sb[r.athlete_id] = r
    from apps.athletes.models import Athlete
    for a in Athlete.objects.filter(pk__in=ids):
        if a.pk not in seen:
            continue
        new = (pb[a.pk].result if a.pk in pb else "", sb[a.pk].result if a.pk in sb else "")
        old = (old_pb.get(a.pk, ""), old_sb.get(a.pk, ""))
        if new != old:
            print("   DIFF", a, "было", old, "стало", new)
