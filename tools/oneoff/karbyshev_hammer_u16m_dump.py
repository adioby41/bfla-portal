# Только чтение: молот юноши U16 Карбышева — что на сайте.
from apps.competitions.models import CompetitionEvent
from apps.entries.models import EntryRow
from apps.protocols.models import HeatEntry

DRY = True
e = CompetitionEvent.objects.get(competition_id=6, discipline__code="hammer", sex="M", age_group__category="U16")
print("EV", e.pk, e.results_official_at, e.official_round, e.multi_round)
for i in HeatEntry.objects.filter(heat__event=e).select_related("heat", "entry_row", "athlete").order_by("heat__round", "position"):
    print("I", i.heat.round, i.position, i.entry_row.bib, i.athlete.full_name, i.athlete.status, "|", i.status, i.result, i.place, i.rank, i.attempts)
for r in EntryRow.objects.filter(entry__competition_id=6, bib=186).select_related("athlete", "event__discipline"):
    print("BIB186", r.athlete.full_name, r.event.discipline.code, r.event.sex, r.event.age_group.category)
from apps.athletes.models import Athlete
for a in Athlete.objects.filter(last_name="Анисковец"):
    print("ATH", a.pk, a.full_name, a.sex, a.birth_date, a.status)
