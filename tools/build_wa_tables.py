"""Разбор текста «World Athletics Scoring Tables of Athletics» (издание 2025) в apps/scoring/data/wa_tables.json.

Запуск: python tools/build_wa_tables.py <путь к .txt>
В файле: на каждой странице заголовок «MEN'S ... / HOMMES ...», затем строка столбцов с «Points» слева или справа
и строки «очки значение значение - ...». Сохраняются виды, которые есть в справочнике дисциплин портала.
"""

import json
import re
import sys
from pathlib import Path

OUT = Path(__file__).resolve().parent.parent / "apps/scoring/data/wa_tables.json"

# столбец WA (без пробелов) -> код дисциплины портала
COLUMNS = {
    "60m": "run-60", "100m": "run-100", "200m": "run-200", "300m": "run-300", "400m": "run-400", "600m": "run-600",
    "800m": "run-800", "1000m": "run-1000", "1500m": "run-1500", "2000m": "run-2000", "3000m": "run-3000",
    "5000m": "run-5000", "10000m": "run-10000",
    "200msh": "run-200-sh", "300msh": "run-300-sh", "400msh": "run-400-sh", "600msh": "run-600-sh",
    "800msh": "run-800-sh", "1000msh": "run-1000-sh", "1500msh": "run-1500-sh", "3000msh": "run-3000-sh",
    "5000msh": "run-5000-sh",
    "50m": "run-50", "55m": "run-55", "Mile": "run-mile", "Milesh": "run-mile-sh", "2Miles": "run-2miles",
    "2000mSC": "steeple-2000", "3000mSC": "steeple-3000",
    "50mH": "hurdles-50", "55mH": "hurdles-55", "60mH": "hurdles-60", "100mH": "hurdles-100", "110mH": "hurdles-110",
    "300mH": "hurdles-300", "400mH": "hurdles-400",
    "HJ": "high-jump", "PV": "pole-vault", "LJ": "long-jump", "TJ": "triple-jump", "SP": "shot-put", "DT": "discus",
    "HT": "hammer", "JT": "javelin",
    # многоборья: у мужчин семиборье в помещении и десятиборье, у женщин пятиборье в помещении и семиборье
    "Hept.sh": "combined-7-sh", "Dec.": "combined-10", "Pent.sh": "combined-5", "Hept.": "combined-7",
    # ходьба: стадион (метры) и шоссе (км) — разные таблицы и разные виды портала
    "3000mW": "walk-3000", "5000mW": "walk-5000", "10,000mW": "walk-10000", "20,000mW": "walk-20000",
    "road:3kmW": "walk-3km", "road:5kmW": "walk-5km", "road:10kmW": "walk-10km", "road:15kmW": "walk-15km",
    "road:20kmW": "walk-20km", "road:HMW": "walk-half-marathon", "road:35kmW": "walk-35km",
    "road:MarW": "walk-marathon", "road:50kmW": "walk-50km",
    "4x100m": "relay-4x100", "4x400m": "relay-4x400", "4x200msh": "relay-4x200-sh", "4x400msh": "relay-4x400-sh",
    "4x400mix": "relay-mixed-4x400", "4x400mixsh": "relay-mixed-4x400-sh",
    # бег по шоссе: страницы «ROAD RUNNING» (там свой столбец Mile — это не миля на стадионе)
    "road:5km": "road-5km", "road:10km": "road-10km", "road:15km": "road-15km", "road:20km": "road-20km",
    "road:25km": "road-25km", "road:HM": "half-marathon", "road:Marathon": "marathon",
}
FIELD = {"high-jump", "pole-vault", "long-jump", "triple-jump", "shot-put", "discus", "hammer", "javelin"}
MARK = re.compile(r"^\d+(?::\d{1,2}){0,2}[.,]?\d*$")


def split_header(line: str) -> list[str]:
    cols: list[str] = []
    for tok in line.replace("Points", " ").split():
        if tok in ("sh", "Miles", "km", "W", "SC") and cols:
            cols[-1] += tok if tok != "Miles" else "Miles"
        elif tok == "km" and cols:
            cols[-1] += "km"
        else:
            cols.append(tok)
    return cols


def to_number(text: str) -> float:
    total = 0.0
    for piece in text.replace(",", ".").split(":"):
        total = total * 60 + float(piece)
    return total


def build(path: Path) -> dict:
    tables: dict[str, dict[str, dict[int, float]]] = {"M": {}, "F": {}, "X": {}}
    sex, cols, left, road = None, [], True, False
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        m = re.match(r"^(MEN|WOMEN)[’'`]S .* / ", line)
        if m:
            sex = "M" if m.group(1) == "MEN" else "F"
            road = "ROAD" in line          # бег и ходьба по шоссе: свои таблицы (и своя миля)
            cols = []
            continue
        if "Points" in line and sex:
            cols = split_header(line)
            left = line.lstrip().startswith("Points")
            continue
        if not cols or not sex:
            continue
        tok = line.split()
        if len(tok) != len(cols) + 1:
            continue
        pts_s, vals = (tok[0], tok[1:]) if left else (tok[-1], tok[:-1])
        if not pts_s.isdigit() or not all(v == "-" or MARK.match(v) for v in vals):
            continue
        for col, v in zip(cols, vals):
            code = COLUMNS.get(("road:" if road else "") + col.replace(" ", ""))
            if v == "-" or not code:
                continue
            target = "X" if "mixed" in code else sex
            tables[target].setdefault(code, {})[int(pts_s)] = to_number(v)
    out: dict = {}
    for s, per in tables.items():
        for code, rows in per.items():
            out.setdefault(s, {})[code] = [[p, rows[p]] for p in sorted(rows, reverse=True)]
    return out


if __name__ == "__main__":
    data = build(Path(sys.argv[1]))
    OUT.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    for s, per in data.items():
        print(s, len(per), "видов,", sum(len(v) for v in per.values()), "строк")
