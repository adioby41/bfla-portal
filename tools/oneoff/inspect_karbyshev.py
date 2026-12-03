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

import hashlib
from django.utils import timezone

if c.schedule_file:
    data = c.schedule_file.open("rb").read()
    print("SCHEDULE_FILE", c.schedule_file.name, len(data), hashlib.sha256(data).hexdigest())
    try:
        import io
        from pypdf import PdfReader
        for page in PdfReader(io.BytesIO(data)).pages:
            print("SCHEDTXT<<<")
            print(page.extract_text())
            print(">>>")
    except Exception as exc:
        print("NO_PDF_TEXT", exc)
for e in c.events.select_related("discipline", "age_group").order_by("start_at", "sex"):
    t = timezone.localtime(e.start_at).strftime("%d.%m %H:%M") if e.start_at else "-"
    print("TIME", t, e.age_group.category, e.sex, e.discipline.code, e.multi_round)
    try:
        from apps.competitions.services import rounds as round_service
        for r in round_service.rows(e):
            print("   ROUND", timezone.localtime(r["start"]).strftime("%d.%m %H:%M") if r.get("start") else "-", r.get("label"))
    except Exception as exc:
        print("   NOROUNDS", exc)
