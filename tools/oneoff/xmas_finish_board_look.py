# Только чтение: что в канале табло FinishLynx №27 за 21.12 — виды кадров и примеры кадров T (бегущее время).
from collections import Counter
from pathlib import Path

from django.conf import settings

from apps.lynx.services import field_stream as fs

DRY = True
d = Path(settings.LYNX_LOG_DIR) / "ingest" / "2026-12-21"
for f in sorted(d.glob("c27-finish_board-*.raw")):
    frames = fs.StreamDecoder().feed(f.read_bytes())
    kinds = Counter(fr.partition(fs.STX)[0][:3] for fr in frames)
    print("ФАЙЛ", f.name, len(frames), dict(kinds))
    ts = [fr.partition(fs.STX)[2].partition(fs.ETX)[0].strip() for fr in frames if fr.startswith("T")]
    print("T_ПЕРВЫЕ", ts[:40])
    print("T_ПОДРЯД_РАЗНЫХ", sum(1 for a, b in zip(ts, ts[1:]) if a != b), "из", len(ts))
    seen = []
    for t in ts:
        if not seen or seen[-1] != t:
            seen.append(t)
    print("T_СМЕНЫ_ПРИМЕР", seen[1000:1060])
