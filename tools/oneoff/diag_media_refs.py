"""Только чтение: какие файлы media/competitions привязаны к соревнованиям, а какие ни к чему (сироты)."""
DRY = True
import os
from django.conf import settings
from apps.competitions.models import Competition

FIELDS = ("image", "protocol_logo", "partners_image", "regulations", "rules_file", "schedule_file", "records_file")
used = {}
for c in Competition.objects.all():
    for f in FIELDS:
        v = getattr(c, f, None)
        if v:
            used[v.name] = f"{c.pk} «{c.name}» {f} создано {c.created_at:%d.%m.%Y}" if hasattr(c, "created_at") else f"{c.pk} «{c.name}» {f}"
root = os.path.join(settings.MEDIA_ROOT, "competitions")
for r, _, fs in os.walk(root):
    for name in sorted(fs):
        p = os.path.join(r, name)
        rel = os.path.relpath(p, settings.MEDIA_ROOT)
        st = os.stat(p)
        import datetime
        when = datetime.datetime.fromtimestamp(st.st_mtime).strftime("%d.%m.%Y %H:%M")
        print("REF" if rel in used else "ORPHAN", round(st.st_size / 1e6, 2), "МБ", when, rel, "->", used.get(rel, ""))
