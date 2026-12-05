# Только чтение: ЛР/СБ в колонках метаний Карбышева после выкладки PR #120 и пересчёта.
from apps.athletes.services import records
from apps.competitions.models import CompetitionEvent
from apps.protocols.models import HeatEntry

DRY = True
for pk in (204, 190):
    ev = CompetitionEvent.objects.select_related("discipline", "age_group", "competition").get(pk=pk)
    items = list(HeatEntry.objects.filter(heat__event=ev).select_related("athlete"))
    pb, sb = records.athlete_bests(ev, [i.athlete_id for i in items])
    print("EVENT", pk, ev.age_group.category, ev.sex, ev.discipline.code, records.event_kg(ev))
    for i in items:
        print("  ", i.athlete, "PB", pb.get(i.athlete_id, ""), "SB", sb.get(i.athlete_id, ""))
