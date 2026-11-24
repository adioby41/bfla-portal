"""Очки World Athletics (Scoring Tables of Athletics, издание 2025).

Таблицы лежат в apps/scoring/data/wa_tables.json (собирает tools/build_wa_tables.py): пол -> код дисциплины -> [[очки, результат], ...].
Результат между двумя табличными значениями получает меньшие очки; лучше лучшего табличного даёт максимум таблицы, хуже худшего 0.
Ручной хронометраж: +0,24 с для бега и барьеров до 200 м включительно, +0,14 с для 300 и 400 м (и 400 м с/б).
"""

from __future__ import annotations

import json
from bisect import bisect_left, bisect_right
from dataclasses import dataclass
from decimal import Decimal
from functools import lru_cache
from pathlib import Path

DATA = Path(__file__).resolve().parent.parent / "data" / "wa_tables.json"
FIELD = {"high-jump", "pole-vault", "long-jump", "triple-jump", "shot-put", "discus", "hammer", "javelin"}
COMBINED = {"combined-5", "combined-7", "combined-7-sh", "combined-10"}   # сумма очков многоборья: больше — лучше
ADD_024 = {"run-60", "run-100", "run-200", "hurdles-60", "hurdles-100", "hurdles-110"}
ADD_014 = {"run-300", "run-400", "hurdles-300", "hurdles-400"}


@lru_cache(maxsize=1)
def _tables() -> dict:
    raw = json.loads(DATA.read_text(encoding="utf-8"))
    out: dict = {}
    for sex, per in raw.items():
        for code, rows in per.items():
            rows = sorted(rows, key=lambda r: r[1])  # по возрастанию результата
            out[(sex, code)] = ([r[1] for r in rows], [r[0] for r in rows])
    return out


# ходьба на стадионе (метры) — таблицы WA 3000mW…20,000mW; они же пока и для шоссе (км)
ALIASES = {"walk-3000": "walk-3km", "walk-5000": "walk-5km", "walk-10000": "walk-10km", "walk-20000": "walk-20km"}


def has_table(sex: str, code: str) -> bool:
    return (sex, ALIASES.get(code, code)) in _tables()


def to_number(value) -> float:
    """'10.43', '2:11.53', '1:02:03' или число."""
    if isinstance(value, (int, float, Decimal)):
        return float(value)
    total = 0.0
    for piece in str(value).strip().replace(",", ".").split(":"):
        total = total * 60 + float(piece)
    return total


def points(sex: str, code: str, mark, manual: bool = False) -> int:
    """Очки WA за результат (секунды или метры). 0, если таблицы нет или результата нет."""
    table = _tables().get((sex, ALIASES.get(code, code)))
    if table is None or mark in (None, "", 0):
        return 0
    marks, pts = table
    value = to_number(mark)
    if code in FIELD or code in COMBINED:
        i = bisect_right(marks, value + 1e-9)  # лучший табличный результат <= value
        return pts[i - 1] if i else 0
    if manual:
        value += 0.24 if code in ADD_024 else (0.14 if code in ADD_014 else 0.0)
    i = bisect_left(marks, value - 1e-9)  # первый табличный результат >= value (по времени хуже или равен)
    return pts[i] if i < len(pts) else 0


@dataclass
class Performance:
    athlete: str
    team: str
    sex: str
    code: str
    mark: object
    manual: bool = False
    label: str = ""


@dataclass
class Ranked:
    place: int
    perf: Performance
    points: int


def top(performances: list[Performance], sex: str, limit: int = 10) -> list[Ranked]:
    """Лучшие результаты одного пола по очкам WA. Один спортсмен может попасть несколько раз (разные виды)."""
    scored = [(points(p.sex, p.code, p.mark, p.manual), p) for p in performances if p.sex == sex]
    scored = [(pts, p) for pts, p in scored if pts > 0]
    scored.sort(key=lambda t: -t[0])
    out: list[Ranked] = []
    for i, (pts, p) in enumerate(scored[:limit]):
        place = out[-1].place if out and out[-1].points == pts else i + 1
        out.append(Ranked(place, p, pts))
    return out
