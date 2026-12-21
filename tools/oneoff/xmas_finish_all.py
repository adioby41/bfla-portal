# Только чтение: все кадры забегов FinishLynx №27 за 21.12 по порядку прихода (сырой поток, канал finish).
from pathlib import Path

from django.conf import settings

from apps.lynx.services import field_stream as fs
from apps.lynx.services import finish_stream as finish

DRY = True
d = Path(settings.LYNX_LOG_DIR) / "ingest" / "2026-12-21"
for f in sorted(d.glob("c27-finish-*.raw")):
    for n, fr in enumerate(fs.StreamDecoder().feed(f.read_bytes()), 1):
        run = finish.parse_run(fr)
        if run is None:
            print("КАДР", n, "не забег", fr[:60].replace("\x05", "|"))
            continue
        rows = " ; ".join(f"{r.place or ''}|{r.lane or ''}|{r.bib or ''}|{r.name}|{r.time or r.status or ''}" for r in run.rows)
        print("КАДР", n, f"{run.event_no}/{run.round}/{run.heat}", run.event_name, "|", "ОФИЦ" if run.lynx_official else "неоф",
              "| ветер", run.wind_text, "| финиш" if run.finished else "| идёт", "||", rows)
