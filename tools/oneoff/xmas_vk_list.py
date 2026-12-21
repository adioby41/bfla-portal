# Рождественские старты (№27), 21.12.2026: только чтение — кто сейчас в/к во всех видах.
from apps.competitions.models import Competition
from apps.entries.models import EntryRow

DRY = True
c = Competition.objects.get(pk=27)
rows = EntryRow.entered(c).filter(participation="vk").select_related("athlete", "event__discipline")
print("ВК_СПИСОК", len(rows))
for r in sorted(rows, key=lambda r: (r.event.short_label, r.athlete.last_name)):
    print("ВК", r.athlete.last_name, r.athlete.first_name, "|", r.event.short_label, "|", r.bib, "| 1-я обл", r.first_part, "2-я", r.second_part, "| scoring", r.scoring_part())
