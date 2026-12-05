# Только чтение: где СБ лучше ЛР (тот же вид). Пример: Бушунова Дарья, Карбышева.
from collections import Counter

from apps.athletes.models import Athlete, PersonalBest, SeasonBest

DRY = True

for a in Athlete.objects.filter(last_name__icontains="Бушунова"):
    print("ATH", a.pk, a.last_name, a.first_name, a.birth_date)
    for b in PersonalBest.objects.filter(athlete=a).select_related("discipline"):
        print("  PB", b.discipline.code, b.result, b.value, b.implement, b.date, b.source, b.competition)
    for b in SeasonBest.objects.filter(athlete=a).select_related("discipline").order_by("season"):
        print("  SB", b.season, b.discipline.code, b.result, b.value, b.implement, b.date, b.source, b.competition)
    from apps.athletes.models import ProtocolResult
    for r in ProtocolResult.objects.filter(athlete=a).select_related("discipline").order_by("date"):
        print("  R", r.date, r.discipline.code, r.result, r.value, repr(r.implement), r.competition[:60])

pbs = {(p.athlete_id, p.discipline_id): p for p in PersonalBest.objects.exclude(value=None).select_related("discipline")}
bad = Counter()
total = 0
examples = []
for s in SeasonBest.objects.exclude(value=None).iterator(chunk_size=5000):
    p = pbs.get((s.athlete_id, s.discipline_id))
    if p is None:
        bad["СБ без ЛР"] += 1
        continue
    total += 1
    lower = p.discipline.lower_is_better
    if (s.value < p.value) if lower else (s.value > p.value):
        key = "снаряд разный" if s.implement != p.implement else ("ЛР с WA/источник" if p.source else "тот же снаряд")
        bad[(s.season, key)] += 1
        if len(examples) < 40:
            examples.append((s.athlete_id, p.discipline.code, s.season, s.result, repr(s.implement), p.result, repr(p.implement), p.source))
print("TOTAL pairs", total)
for k, v in sorted(bad.items(), key=str):
    print("BAD", k, v)
for e in examples:
    print("EX", e)
