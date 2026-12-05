# Карбышев 05.12, 300 м девушки U16: осмотр забегов и поиск Тищенко №32, Коноволюк №31, Плечко №109 (только чтение).
from apps.athletes.models import Athlete
from apps.competitions.models import CompetitionEvent
from apps.entries.models import EntryRow
from apps.protocols.models import HeatEntry

DRY = True

e = CompetitionEvent.objects.get(competition_id=6, discipline__code="run-300-sh", sex="F", age_group__category="U16")
print("EV", e.pk)
for h in e.heats.all():
    print("H", h.pk, h.round, h.number, h.start_at, [(i.pk, i.position, i.entry_row.bib, i.athlete.last_name, i.result, i.status)
                                                    for i in h.entries.order_by("position")])
for bib in (31, 32, 109):
    for r in EntryRow.objects.filter(entry__competition_id=6, bib=bib).select_related("athlete", "event__discipline", "event__age_group", "entry__organization"):
        print("ROW", bib, r.pk, r.athlete_id, r.athlete.full_name, r.athlete.birth_date, r.event.discipline.code, r.event.sex,
              r.event.age_group.category, r.entry_id, r.entry.organization, r.participation, r.status,
              [(i.heat.number, i.position) for i in r.heat_entries.select_related("heat")])
for last, first in (("Тищенко", "Алеся"), ("Коноволюк", "Ксения")):
    for a in Athlete.objects.filter(last_name__iexact=last):
        print("ATH", a.pk, a.full_name, a.birth_date, a.sex, a.status)
