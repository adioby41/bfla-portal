# Только чтение: рекорды РБ, рекорды ЧРБ (по архиву протоколов) и лидеры сезона 2026 для макета протоколов.
DRY = True
from datetime import date
from django.db.models import Q
from apps.athletes.models import NationalRecord, ProtocolResult
from apps.athletes.services.records import belarus_q
from apps.competitions.models import Discipline, MeetRecordSet

print("MeetRecordSet:", list(MeetRecordSet.objects.values_list("id", "name")))
WANT = [("run-100", "M"), ("long-jump", "F"), ("high-jump", "F"), ("relay-4x100", "M"), ("combined-7", "F")]
for code, sex in WANT:
    ds = list(Discipline.objects.filter(Q(code=code) | Q(code__startswith=code.split("-")[0] + "-")).values_list("id", "code", "name")[:0])
    d = Discipline.objects.filter(code=code).first()
    print("\n=====", code, sex, d and d.name)
    if d is None:
        print("  кодов похожих:", list(Discipline.objects.filter(code__icontains=code.split("-")[-1]).values_list("code", flat=True)[:20]))
        continue
    for r in NationalRecord.objects.filter(discipline=d, sex=sex, category="RB"):
        print("  RB:", r.result, "|", r.athletes, "|", r.date, "|", r.place, "| short:", r.short_track, r.variant)
    lower = d.lower_is_better
    order = "value" if lower else "-value"
    base = ProtocolResult.objects.filter(discipline=d, athlete__sex=sex).exclude(value=None).select_related("athlete")
    # лидеры сезона 2026, лето (апрель-октябрь), белорусы
    s26 = base.filter(date__gte=date(2026, 4, 1), date__lte=date(2026, 10, 31)).filter(belarus_q())
    seen = set(); k = 0
    for p in s26.order_by(order, "date"):
        if p.athlete_id in seen: continue
        seen.add(p.athlete_id); k += 1
        print(f"  SB26 {k}: {p.result} w={p.wind} | {p.athlete.last_name} {p.athlete.first_name} | {p.date} | {p.competition[:70]}")
        if k >= 3: break
    # ЧРБ на стадионе: все годы
    champ = base.filter(Q(competition__icontains="чемпионат республики беларусь") | Q(competition__icontains="чемпионат рб")
                        | Q(archive_competition__name__icontains="чемпионат республики беларусь"))
    champ = champ.exclude(Q(competition__icontains="помещ") | Q(competition__icontains="зимн") | Q(competition__icontains="манеж")
                          | Q(competition__icontains="юниор") | Q(competition__icontains="молод") | Q(competition__icontains="U2")
                          | Q(competition__icontains="ветеран") | Q(competition__icontains="эстафет"))
    print("  соревнований ЧРБ в выборке:", champ.values("competition").distinct().count())
    for p in champ.order_by(order, "date")[:6]:
        print(f"  CR: {p.result} w={p.wind} | {p.athlete.last_name} {p.athlete.first_name} | {p.date} | {p.competition[:80]} | {p.round}")
