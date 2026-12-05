# Только чтение: ОДМ 2026, молот 56.33 (10.06.2026). Кто это, какие у него результаты ОДМ, сколько видов молота в протоколе ОДМ.
import glob, os
from collections import Counter
from datetime import date
from decimal import Decimal

from apps.athletes.models import ArchiveCompetition, ProtocolResult

DRY = True

hits = ProtocolResult.objects.filter(date=date(2026, 6, 10), value=Decimal("56.33")).select_related("athlete", "discipline")
for r in hits:
    a = r.athlete
    print("HIT", r.pk, a.pk, a, a.birth_date, a.sex, r.discipline.code, r.result, r.place, repr(r.event_label), repr(r.implement), r.competition, r.source, r.archive_competition_id)
    for x in ProtocolResult.objects.filter(athlete=a).select_related("discipline").order_by("date"):
        print("   ATH", x.pk, x.date, x.discipline.code, x.result, x.place, repr(x.round), repr(x.event_label), repr(x.implement), x.competition[:60], "|", x.source)

odm = ProtocolResult.objects.filter(competition__icontains="Олимпийские дни", date__year=2026)
print("ODM rows", odm.count())
print("ODM sources", Counter(odm.values_list("source", flat=True)))
print("ODM archive", Counter(odm.values_list("archive_competition_id", flat=True)))
for ac in ArchiveCompetition.objects.filter(name__icontains="Олимпийские дни", start_date__year=2026):
    print("ARCH", ac.pk, ac.name, ac.start_date, ac.end_date, ac.results, ac.sources)
cnt = Counter((d, c, s, lbl, imp) for d, c, s, lbl, imp in odm.values_list("date", "discipline__code", "athlete__sex", "event_label", "implement"))
for k, v in sorted(cnt.items(), key=lambda kv: (str(kv[0][0]), kv[0][1], kv[0][2])):
    print("EV", *k, v)
for r in odm.filter(discipline__code__icontains="hammer").select_related("athlete").order_by("date", "athlete__sex", "place"):
    print("HAM", r.pk, r.date, r.athlete.sex, r.place, r.result, r.athlete, r.athlete.birth_date, repr(r.event_label), repr(r.implement), r.round)
for r in odm.filter(discipline__code__icontains="discus").select_related("athlete").order_by("date", "athlete__sex", "place"):
    print("DIS", r.pk, r.date, r.athlete.sex, r.place, r.result, r.athlete, r.athlete.birth_date, repr(r.event_label), repr(r.implement))
for pat in ("/opt/bfla-portal/**/*лимпий*", "/opt/bfla-portal/**/*ОДМ*", "/srv/**/*лимпий*", "/var/**/*лимпий*"):
    for p in glob.glob(pat, recursive=True)[:20]:
        print("FILE", p, os.path.getsize(p))
