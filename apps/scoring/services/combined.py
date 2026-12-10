"""Очки многоборья по таблицам IAAF (2001, перепечатка 2016): P = a*(b - T)**c для бега, a*(M - b)**c для прыжков и метаний.

Результат округляется вниз до целого. Ручной хронометраж: к времени прибавляется поправка 0,24 с (до 200 м) или 0,14 с (400 м).
Прыжки считаются в сантиметрах, метания в метрах, бег в секундах.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from decimal import Decimal

TRACK, JUMP, THROW = "track", "jump", "throw"

# (пол, вид) -> (a, b, c). Вид: бег по длине, барьеры с H, HJ PV LJ, SP DT JT.
_PARAMS: dict[tuple[str, str], tuple[float, float, float]] = {
    ("M", "100"): (25.4347, 18.00, 1.81), ("M", "200"): (5.8425, 38.00, 1.81), ("M", "400"): (1.53775, 82.00, 1.81),
    ("M", "1500"): (0.03768, 480.00, 1.85), ("M", "110H"): (5.74352, 28.50, 1.92),
    ("M", "HJ"): (0.8465, 75.00, 1.42), ("M", "PV"): (0.2797, 100.00, 1.35), ("M", "LJ"): (0.14354, 220.00, 1.40),
    ("M", "SP"): (51.39, 1.50, 1.05), ("M", "DT"): (12.91, 4.00, 1.10), ("M", "JT"): (10.14, 7.00, 1.08),
    ("M", "60"): (58.0150, 11.50, 1.81), ("M", "1000"): (0.08713, 305.50, 1.85), ("M", "60H"): (20.5173, 15.50, 1.92),
    ("F", "200"): (4.99087, 42.50, 1.81), ("F", "800"): (0.11193, 254.00, 1.88), ("F", "100H"): (9.23076, 26.70, 1.835),
    ("F", "HJ"): (1.84523, 75.00, 1.348), ("F", "LJ"): (0.188807, 210.00, 1.41), ("F", "SP"): (56.0211, 1.50, 1.05),
    ("F", "JT"): (15.9803, 3.80, 1.04),
    ("F", "100"): (17.8570, 21.0, 1.81), ("F", "400"): (1.34285, 91.7, 1.81), ("F", "1500"): (0.02883, 535, 1.88),
    ("F", "PV"): (0.44125, 100, 1.35), ("F", "DT"): (12.3311, 3.00, 1.10),
    ("F", "60H"): (20.0479, 17.00, 1.835), ("F", "60"): (46.0849, 13.0, 1.81),
}

PART_NAMES = {
    "60": "60 м", "100": "100 м", "200": "200 м", "400": "400 м", "800": "800 м", "1000": "1000 м", "1500": "1500 м",
    "60H": "60 м с/б", "100H": "100 м с/б", "110H": "110 м с/б", "HJ": "Высота", "PV": "Шест", "LJ": "Длина",
    "SP": "Ядро", "DT": "Диск", "JT": "Копьё",
}

# Программы многоборий по порядку видов (Правило 200 WA и зальные программы).
PROGRAMS: dict[str, list[str]] = {
    "DEC_M": ["100", "LJ", "SP", "HJ", "400", "110H", "DT", "PV", "JT", "1500"],
    "DEC_F": ["100", "DT", "PV", "JT", "400", "100H", "LJ", "SP", "HJ", "1500"],
    "HEP_F": ["100H", "HJ", "SP", "200", "LJ", "JT", "800"],
    "HEP_M_INDOOR": ["60", "LJ", "SP", "HJ", "60H", "PV", "1000"],
    "PEN_M": ["LJ", "JT", "200", "DT", "1500"],
    "PEN_F_INDOOR": ["60H", "HJ", "SP", "LJ", "800"],
    "PEN_M_INDOOR": ["60H", "LJ", "SP", "HJ", "1000"],
    "OCT_M": ["100", "LJ", "SP", "400", "110H", "HJ", "JT", "1000"],
}


def kind(part: str) -> str:
    if part in ("HJ", "PV", "LJ"):
        return JUMP
    if part in ("SP", "DT", "JT"):
        return THROW
    return TRACK


def parts(sex: str, program: str) -> list[str]:
    return list(PROGRAMS[program])


def _seconds(value) -> float:
    """Время '10.43', '2:11.53' или число секунд."""
    if isinstance(value, (int, float, Decimal)):
        return float(value)
    text = str(value).strip().replace(",", ".")
    total = 0.0
    for piece in text.split(":"):
        total = total * 60 + float(piece)
    return total


def points(sex: str, part: str, mark, manual: bool = False) -> int:
    """Очки за один вид. mark: секунды / метры (метания и прыжки; прыжки в метрах, как в протоколах). 0, если результата нет."""
    try:
        a, b, c = _PARAMS[(sex, part)]
    except KeyError:
        raise ValueError(f"Нет таблицы многоборья для {sex} {part}")
    if mark in (None, "", 0):
        return 0
    k = kind(part)
    if k == TRACK:
        t = _seconds(mark)
        if manual:
            t += 0.14 if part == "400" else (0.24 if part in ("60", "100", "200", "60H", "100H", "110H") else 0.0)
        base = b - t
    elif k == JUMP:
        base = float(mark) * 100 - b
    else:
        base = float(mark) - b
    if base <= 0:
        return 0
    return math.floor(a * base ** c + 1e-9)


@dataclass
class PartScore:
    part: str
    mark: str
    points: int
    total: int


def running_totals(sex: str, program: str, marks: dict[str, object], manual: set[str] | None = None) -> list[PartScore]:
    """Очки по каждому виду и накопленная сумма после него. Пропущенные виды дают 0 очков и не прерывают сумму."""
    manual = manual or set()
    out, total = [], 0
    for part in PROGRAMS[program]:
        mark = marks.get(part)
        pts = points(sex, part, mark, part in manual) if mark not in (None, "") else 0
        total += pts
        out.append(PartScore(part, "" if mark is None else str(mark), pts, total))
    return out


def default_program(code: str, sex: str, indoor: bool = False) -> list[str]:
    """Программа по дисциплине суммы: десятиборье, семиборье (у мужчин зальное), пятиборье, восьмиборье U18.
    Для остальных (4-, 6-, 9-борье и нестандартные программы) виды задаются в настройках вида."""
    n = code.removesuffix("-sh")
    key = {("combined-10", "M"): "DEC_M", ("combined-10", "F"): "DEC_F", ("combined-7", "F"): "HEP_F",
           ("combined-7", "M"): "HEP_M_INDOOR", ("combined-5", "F"): "PEN_F_INDOOR",
           ("combined-8", "M"): "OCT_M"}.get((n, sex))
    if n == "combined-5" and sex == "M":
        key = "PEN_M_INDOOR" if indoor or code.endswith("-sh") else "PEN_M"
    return list(PROGRAMS[key]) if key else []


ALIASES = {"60": "60", "100": "100", "200": "200", "400": "400", "800": "800", "1000": "1000", "1500": "1500",
           "60СБ": "60H", "60H": "60H", "100СБ": "100H", "100H": "100H", "110СБ": "110H", "110H": "110H",
           "HJ": "HJ", "ВЫСОТА": "HJ", "PV": "PV", "ШЕСТ": "PV", "LJ": "LJ", "ДЛИНА": "LJ", "SP": "SP", "ЯДРО": "SP",
           "DT": "DT", "ДИСК": "DT", "JT": "JT", "КОПЬЁ": "JT", "КОПЬЕ": "JT"}


def parse_program(text: str) -> list[str]:
    """«100, LJ, SP, HJ, 400» или «100, длина, ядро, высота, 400» -> коды видов. Неизвестный вид — ValueError."""
    out = []
    for piece in (text or "").replace(";", ",").split(","):
        key = piece.strip().upper().replace(" ", "").replace("М", "") if piece.strip()[:1].isdigit() else piece.strip().upper()
        key = key.replace("С/Б", "СБ")
        if not key:
            continue
        if key not in ALIASES:
            raise ValueError(f"Неизвестный вид многоборья: {piece.strip()}")
        out.append(ALIASES[key])
    return out


def has_table(sex: str, part: str) -> bool:
    return (sex, part) in _PARAMS


def places(totals: dict) -> dict:
    """Места по сумме очков: больше очков — выше; равная сумма делит место, следующее пропускается (TR 39.12).
    None (нет суммы) — без места."""
    scored = sorted((v for v in totals.values() if v is not None), reverse=True)
    return {k: (1 + sum(1 for x in scored if x > v) if v is not None else None) for k, v in totals.items()}


@dataclass
class Standing:
    """Очки по видам, сумма после каждого вида и место по сумме после него (None — вид ещё не проведён)."""

    points: list
    totals: list
    places: list


def standings(rows: dict, n: int) -> dict:
    """rows: ключ -> очки по видам (None — результата нет: вид не проведён или спортсмен не выступал).
    Сумма после вида есть, если вид у спортсмена есть (очки, 0 у DNF/NM); место — среди тех, у кого она есть."""
    out = {}
    for key, pts in rows.items():
        pts = list(pts[:n]) + [None] * (n - len(pts))
        totals, total = [], 0
        for p in pts:
            total += p or 0
            totals.append(total if p is not None else None)
        out[key] = Standing(pts, totals, [None] * n)
    for i in range(n):
        ranked = places({k: s.totals[i] for k, s in out.items()})
        for k, s in out.items():
            s.places[i] = ranked[k]
    return out
