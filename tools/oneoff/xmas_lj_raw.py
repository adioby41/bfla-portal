# Только чтение: сырой поток секторов FieldLynx №27 за 21.12 (UTF-16LE): все пакеты с № 79 / Козловская.
from pathlib import Path

from django.conf import settings

DRY = True
d = Path(settings.LYNX_LOG_DIR) / "ingest" / "2026-12-21"
for f in sorted(d.glob("c27-field[0-9]*.raw")):
    text = f.read_bytes().decode("utf-16-le", "replace")
    recs = text.split("\x01")
    print("ФАЙЛ", f.name, "пакетов", len(recs))
    for n, r in enumerate(recs):
        t = r.replace("\x05", "|").replace("\x02", "~").replace("\x03", "").replace("\x04", "")
        t = " ".join(t.split())
        if "Козлов" in t or "|79|" in t:
            print("R79", f.name[:10], n, t[:260])
