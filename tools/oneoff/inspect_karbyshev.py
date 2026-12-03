# Только чтение: возрастные группы, виды, файлы и тексты соревнования №6 (турнир памяти Карбышева).
from apps.competitions.models import Competition

DRY = True

c = Competition.objects.get(pk=6)
print("COMP", c.pk, c.name, c.season, c.start_date, c.end_date, c.city, "|", c.venue, "|", c.arena)
for f in ("regulations", "rules_file", "schedule_file", "image", "protocol_logo", "partners_image"):
    print("FILE", f, getattr(c, f).name)
print("PHOTO", c.photo_report_url)
print("CONTACTS<<<")
print(c.contacts)
print(">>>")
for field in c._meta.fields:
    if field.get_internal_type() in ("TextField",) or field.name in ("level", "team_scoring", "foreign_entries", "entries_mode"):
        print("FIELD", field.name, repr(getattr(c, field.name))[:400])
