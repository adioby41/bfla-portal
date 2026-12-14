# Рождественские старты: что сейчас в базе (только чтение)
from apps.competitions.models import Competition, Discipline, Venue

DRY = True

for c in Competition.objects.filter(name__icontains="Рождеств"):
    print("COMP", c.pk, c.name, c.level, c.season, c.city, "|", c.venue, "| arena", c.arena_id,
          c.start_date, c.end_date, c.entries_mode, c.entries_deadline, c.published, c.file_code,
          "| schedule_file", c.schedule_file, "| regs", c.regulations)
    print("  groups", [(g.pk, g.category, g.birth_year_from, g.birth_year_to) for g in c.age_groups.all()])
    print("  events", c.events.count())
    for f in Competition._meta.fields:
        print("   ", f.name, "=", repr(getattr(c, f.name))[:80])
print("VENUES")
for v in Venue.objects.all():
    print(" ", v.pk, v.name, v.city, v.kind, v.lanes, v.straight_lanes, v.oval_lanes)
print("DISC")
for d in Discipline.objects.filter(code__regex=r"^(run-(60|150|300|600|2000)(-sh)?|hurdles-60|high-jump|pole-vault|long-jump|triple-jump)$|jump"):
    print(" ", d.pk, d.code, d.name, d.short_name, d.group, d.sex, d.short_track, d.implement)
print("other comps in Minsk indoor:")
for c in Competition.objects.filter(arena__isnull=False).order_by("-start_date")[:8]:
    print(" ", c.pk, c.name, c.arena_id, c.venue)
