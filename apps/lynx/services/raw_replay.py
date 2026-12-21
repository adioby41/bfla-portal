"""Сверка с сырым потоком Сборщика: дочитать то, что сохранено в файл, но не попало в базу.

Сырой поток каждого канала Сборщика портал пишет всегда (lynx_logs/ingest/<день>/c<соревнование>-<канал>…raw),
ещё до разбора. Если разбор сорвался (перезапуск сервера, обрыв базы), байты остались в файле. Здесь файлы
перечитываются целиком и в базу дописывается только то, чего в ней нет:
- попытки FieldLynx (канал field): ключ «вид, круг, номер, попытка или высота», последний пакет по ключу;
- забеги FinishLynx (канал finish): забег, которого в базе нет совсем, по последнему кадру.
Что уже есть в базе, не трогается: правки и утверждения секретаря не перетираются.
Случай 21.12.2026, Рождественские старты: 3-и попытки 16 спортсменок длины Ж были в сыром потоке, в базе нет."""

from __future__ import annotations

import logging
import re
from datetime import date
from decimal import Decimal
from pathlib import Path

from django.conf import settings
from django.utils import timezone

from ..models import LiveAttempt, LiveRun
from . import field_stream as fs
from . import finish_stream as finish
from . import ingest, push

log = logging.getLogger(__name__)


def raw_files(competition, channel: str, day: date | None = None) -> list[Path]:
    """Сырые файлы канала за день, по времени записи (раньше начатые сессии первыми)."""
    day = day or timezone.localdate()
    folder = Path(settings.LYNX_LOG_DIR) / "ingest" / day.isoformat()
    if not folder.is_dir():
        return []
    # «field3-<сессия>.raw», «finish-<сессия>.raw»; табло (field_board, finish_board) не берём
    name = re.compile(rf"^c{competition.pk}-{channel}\d*-")
    files = [f for f in folder.glob(f"c{competition.pk}-{channel}*.raw") if name.match(f.name)]
    return sorted(files, key=lambda f: f.stat().st_mtime)


def _frames(path: Path) -> list[str]:
    return fs.StreamDecoder().feed(path.read_bytes())


def reconcile(competition, day: date | None = None) -> dict:
    """Дописать в базу попытки и забеги из сырого потока, которых в ней нет. Возвращает, сколько дописано."""
    events = {e.lynx_number: e for e in competition.events.filter(lynx_number__isnull=False).select_related("discipline")}
    rows: dict[tuple, fs.FieldRow] = {}
    for path in raw_files(competition, "field", day):
        for frame in _frames(path):
            row = fs.parse_frame(frame)
            if not isinstance(row, fs.FieldRow) or row.event_no is None or row.bib is None or row.called:
                continue
            found = ingest.attempt_key(competition, row, events.get(row.event_no))
            if found is None:
                continue
            k = found[0]
            rows[(k["event_no"], k["round"], k["bib"], k["attempt"], Decimal(k["height"]))] = row
    have = {(e, r, b, a, Decimal(h)) for e, r, b, a, h in LiveAttempt.objects.filter(competition=competition)
            .values_list("event_no", "round", "bib", "attempt", "height")}
    added_attempts = 0
    touched: set[int] = set()
    for key, row in rows.items():
        if key in have:
            continue
        if ingest.store_attempt(competition, row, events.get(row.event_no)):
            added_attempts += 1
            touched.add(row.event_no)
    runs: dict[tuple, finish.FinishRun] = {}
    for path in raw_files(competition, "finish", day):
        for frame in _frames(path):
            run = finish.parse_run(frame)
            if run is not None and run.event_no is not None:
                runs[(run.event_no, run.round or 1, run.heat or 1)] = run
    have_runs = set(LiveRun.objects.filter(competition=competition).values_list("event_no", "round", "heat"))
    added_runs = 0
    for key, run in runs.items():
        if key not in have_runs:
            ingest.apply_run(competition, run)
            added_runs += 1
    for number in touched:
        push.notify(competition.pk, {"t": "tables"}, event_no=number)
    if added_attempts or added_runs:
        log.warning("Сверка с сырым потоком, соревнование %s: дописано попыток %s, забегов %s",
                    competition.pk, added_attempts, added_runs)
    return {"attempts": added_attempts, "runs": added_runs}
