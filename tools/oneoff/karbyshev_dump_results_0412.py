# Только чтение: результаты 1 дня (04.12.2026) турнира Карбышева (соревнование №6) для сверки с протоколами.
from django.utils import timezone

from apps.competitions.models import Competition
from apps.protocols.models import HeatEntry

DRY = True

c = Competition.objects.get(pk=6)
for e in c.events.select_related("discipline", "age_group").order_by("start_at", "sex"):
    day = timezone.localtime(e.start_at).date().isoformat() if e.start_at else "-"
    print("EVENT", e.pk, day, timezone.localtime(e.start_at).strftime("%H:%M") if e.start_at else "-",
          e.age_group.category, e.sex, e.discipline.code, "|", e.discipline.name, "| multi", e.multi_round,
          "| official", e.results_official_at, e.official_round)
    if day != "2026-12-04":
        continue
    for h in e.heats.order_by("round", "number"):
        print("  HEAT", h.pk, h.round, h.number, h.name)
        for i in HeatEntry.objects.filter(heat=h).select_related("athlete", "athlete__region", "entry_row").order_by("position"):
            a = i.athlete
            bib = getattr(i.entry_row, "bib", "") or ""
            members = ""
            if i.is_relay:
                members = ",".join(str(getattr(r, "bib", "")) + ":" + r.athlete.last_name for r in
                                   type(i.entry_row).objects.filter(entry_id=i.entry_row.entry_id, event_id=i.entry_row.event_id,
                                                                    relay_leg__isnull=False).select_related("athlete").order_by("relay_leg"))
            print("    R", "|".join(str(x) for x in (
                i.pk, i.position, bib, a.last_name, a.first_name, a.birth_date, i.place, i.result, i.result_value,
                i.status, i.status_note, i.wind, i.reaction, i.rank, i.manual, i.meet_record, i.note,
                " ".join(str(t) for t in (i.attempts or [])), i.jump_off, members)))
