# Только чтение: у кого на соревновании №6 СБ лучше ЛР (колонки и отметки PB на странице вида).
from apps.athletes.models import PersonalBest, SeasonBest
from apps.competitions.models import Competition
from apps.protocols.models import HeatEntry

DRY = True

c = Competition.objects.get(pk=6)
n = 0
for ev in c.events.select_related("discipline", "age_group"):
    ids = set(HeatEntry.objects.filter(heat__event=ev).values_list("athlete_id", flat=True))
    pbs = {p.athlete_id: p for p in PersonalBest.objects.filter(athlete_id__in=ids, discipline=ev.discipline).exclude(value=None)}
    lower = ev.discipline.lower_is_better
    for s in SeasonBest.objects.filter(athlete_id__in=ids, discipline=ev.discipline, season=c.start_date.year).exclude(value=None).select_related("athlete"):
        p = pbs.get(s.athlete_id)
        if p and ((s.value < p.value) if lower else (s.value > p.value)):
            n += 1
            print("ROW", ev.age_group.category, ev.sex, ev.discipline.code, s.athlete, "PB", p.result, repr(p.implement), p.date, "SB", s.result, repr(s.implement))
print("TOTAL", n)
