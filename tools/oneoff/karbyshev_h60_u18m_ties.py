# Только чтение: 60 м с/б юноши U18 (Карбышев, №6), тысячные в забегах и состав финала.
from apps.competitions.models import CompetitionEvent
from apps.protocols.models import HeatEntry

DRY = True
event = CompetitionEvent.objects.get(competition_id=6, discipline__code="hurdles-60", sex="M", age_group__category="U18")
print("event", event.pk, "rules", event.advance_rules, "official", event.results_official_at if hasattr(event, "results_official_at") else "")
for i in HeatEntry.objects.filter(heat__event=event).select_related("heat", "entry_row", "athlete").order_by("heat__round", "result_value"):
    print(i.heat.round, i.heat.number, i.position, i.entry_row.bib, i.athlete.last_name, i.result_value, repr(i.result),
          i.status, i.place, i.thousandths, i.updated_at)
