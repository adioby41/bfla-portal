# Только чтение: сырой поток секторов FieldLynx №27 за 21.12 — строки с № 79 и все строки попытки 3 длины Ж (вид 10).
import re
from pathlib import Path

from django.conf import settings

DRY = True
d = Path(settings.LYNX_LOG_DIR) / "ingest" / "2026-12-21"
print("папка", d, d.exists())
files = sorted(d.glob("c27-field*.raw")) if d.exists() else []
for f in files:
    print("ФАЙЛ", f.name, f.stat().st_size)
for f in files:
    text = f.read_bytes().decode("utf-8", "replace")
    for n, line in enumerate(re.split(r"[\r\n]+", text)):
        if re.search(r";(79);", line) or re.search(r"Козлов", line):
            print("R79", f.name, n, line[:220])
