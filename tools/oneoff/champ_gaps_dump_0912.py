"""Пустые места 1–3 и 8 во вкладке «Чемпионаты РБ»: что лежит в базе по этому виду/году (только чтение)."""
DRY = True
from collections import defaultdict

from apps.analytics import services as s
from apps.analytics.views import ALLTIME_M, ALLTIME_F, INDOOR_M, INDOOR_F
from apps.athletes.models import ProtocolResult
from apps.athletes.services.national_titles import category
from apps.competitions.models import Discipline

for sex, lists in (("M", (ALLTIME_M, INDOOR_M)), ("F", (ALLTIME_F, INDOOR_F))):
    for indoor, codes in ((False, lists[0]), (True, lists[1])):
        want = "Чемпионат Беларуси в помещении" if indoor else "Чемпионат Беларуси"
        for code, _ in codes:
            d = Discipline.objects.filter(code=code).first()
            if not d:
                continue
            ch = s.championships.__wrapped__(d.pk, sex, indoor)
            gaps = {r["year"]: [p for p, c in zip(s.CHAMP_PLACES, r["cells"]) if c is None] for r in ch["rows"]}
            gaps = {y: g for y, g in gaps.items() if g and y >= 2009 and [p for p in g if p <= 3]}
            if not gaps:
                continue
            qs = (ProtocolResult.objects.filter(discipline=d, athlete__sex=sex, date__year__in=list(gaps))
                  .filter(competition__iregex=r"чемпионат").select_related("athlete"))
            by = defaultdict(list)
            for r in qs:
                if r.source in ("WA", "EA") or category(r.competition, r.date, d) != want:
                    continue
                by[r.date.year].append(r)
            for y, g in sorted(gaps.items()):
                print(f"### {code} {sex} {'зал' if indoor else 'ст'} {y} пусто {g}")
                for r in sorted(by[y], key=lambda r: (r.round, r.place or 99, r.value or 0)):
                    print(f"  id={r.pk} pl={r.place} rd={r.round!r} res={r.result} v={r.value} impl={r.implement!r} "
                          f"lab={(r.event_label or '')[:30]!r} {r.athlete.last_name} {r.athlete.first_name} src={r.source[:45]}")
