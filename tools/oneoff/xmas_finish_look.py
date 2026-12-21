# Рождественские старты (№27), 21.12.2026: бег. Сырой поток FinishLynx за день против базы (LiveRun).
# Без записи (DRY): отчёт по каждому забегу — есть ли в потоке, есть ли в базе, сколько строк с временем.
import os
from datetime import datetime
from pathlib import Path

from django.conf import settings

from apps.competitions.models import Competition
from apps.lynx.models import IngestCursor, LiveRun
from apps.lynx.services import field_stream as fs
from apps.lynx.services import finish_stream as finish

DRY = True
c = Competition.objects.get(pk=27)
d = Path(settings.LYNX_LOG_DIR) / "ingest" / "2026-12-21"
print("ФАЙЛЫ", sorted(p.name for p in d.glob("c27-*")))
for cur in IngestCursor.objects.filter(competition=c).order_by("ch", "nb", "last_seen"):
    print("КУРСОР", cur.ch, cur.nb, cur.session[:12], cur.node, "seq", cur.last_seq, "last_seen", cur.last_seen)
events = {e.lynx_number: e for e in c.events.filter(lynx_number__isnull=False).select_related("discipline")}
stream = {}
for f in sorted(list(d.glob("c27-finish-*.raw")) + list(d.glob("c27-finish_board-*.raw")), key=os.path.getmtime):
    frames = fs.StreamDecoder().feed(f.read_bytes())
    print("ФАЙЛ", f.name, f.stat().st_size, "кадров", len(frames), "изменён",
          datetime.fromtimestamp(f.stat().st_mtime))
    for fr in frames:
        run = finish.parse_run(fr)
        if run is not None and run.event_no is not None:
            key = (run.event_no, run.round or 1, run.heat or 1)
            stream.setdefault(key, []).append(run)
db = {(r.event_no, r.round, r.heat): r for r in LiveRun.objects.filter(competition=c)}
for key in sorted(set(stream) | set(db)):
    ev = events.get(key[0])
    name = f"{ev.discipline.name} {ev.sex}" if ev else "?"
    runs = stream.get(key, [])
    last = max(runs, key=lambda x: sum(1 for r in x.rows if r.time)) if runs else None
    timed = sum(1 for r in last.rows if r.time) if last else 0
    r = db.get(key)
    db_timed = sum(1 for x in (r.rows if r else []) if x.get("time"))
    print("ЗАБЕГ", key, name, "| в потоке кадров", len(runs), "макс. строк с временем", timed, "всего строк", len(last.rows) if last else 0,
          "| в базе", "да" if r else "НЕТ", "строк с временем", db_timed, "обновлён", r.updated_at if r else "-",
          "| РАСХОЖДЕНИЕ" if (bool(r) != bool(runs) or timed != db_timed) else "")
