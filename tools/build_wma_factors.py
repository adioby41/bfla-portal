"""Коэффициенты WMA 2023 (однолетние) и параметры очков метания веса → apps/scoring/data/wma_2023.json.

Источник: «WMA Age Factors and Parameters for Scoring Combined Events and One Year Age Factors», 2023 Edition
(2023-Age-Factors-WMA.pdf, тот же текст в 2023-WMA-Appendix-B.pdf). Запуск:
    pdftotext -layout 2023-Age-Factors-WMA.pdf factors.txt && python tools/build_wma_factors.py factors.txt
"""

import json
import re
import sys
from pathlib import Path

TARGET = Path(__file__).resolve().parent.parent / "apps" / "scoring" / "data" / "wma_2023.json"
PAGES = {
    "60m": ["run-60", "run-100", "run-200", "run-400", "run-800", "run-1000", "run-1500", "run-mile", "run-3000",
            "run-5000", "run-10000"],
    "Hurdles": ["hurdles-60", "hurdles-short", "hurdles-long", "steeple", "high-jump", "pole-vault", "long-jump",
                "triple-jump", "shot-put", "discus", "hammer"],
    "Javelin": ["javelin", "weight-throw", "walk-3000", "walk-5000", "walk-10000", "walk-20000", "half-marathon",
                "marathon"],
}


def parse(text: str) -> dict:
    factors = {"M": {}, "F": {}}
    sex, cols = None, None
    lines = text.splitlines()
    for n, line in enumerate(lines):
        if "ONE-YEAR AGE FACTORS" in line:
            sex = "F" if "WOMEN" in line else "M"
            cols = None
            continue
        if sex and cols is None and line.strip():
            head = " ".join(lines[n:n + 3])
            if line.lstrip().startswith("Age") or "Hurdles" in line:
                key = "Javelin" if "Javelin" in head else "Hurdles" if "Hurdles" in head else "60m"
                cols = PAGES[key]
            continue
        m = re.match(r"^\s*(\d{2,3})\s+([\d.\s]+)$", line)
        if sex and cols and m:
            values = m.group(2).split()
            if len(values) != len(cols):
                raise ValueError(f"строка {n + 1}: {len(values)} чисел, ожидалось {len(cols)}: {line!r}")
            for code, v in zip(cols, values):
                factors[sex].setdefault(code, {})[int(m.group(1))] = float(v)
    return factors


def weight_params(text: str) -> dict:
    out, sex = {}, None
    for line in text.splitlines():
        if line.strip() == "MEN":
            sex = "M"
        elif line.strip() == "WOMEN":
            sex = "F"
        m = re.match(r"^Weight\s+a=([\d.]+)\s+b=([\d.]+)m\s+c=([\d.]+)", line.strip())
        if m and sex:
            out[sex] = {"A": float(m.group(1)), "B": float(m.group(2)), "C": float(m.group(3))}
    return out


def main(path: str) -> None:
    text = Path(path).read_text(encoding="utf-8")
    data = {"source": "WMA Age Factors 2023 Edition (effective 1/1/2023), one-year age factors",
            "factors": parse(text), "weight_throw": weight_params(text)}
    TARGET.write_text(json.dumps(data, ensure_ascii=False, indent=0, sort_keys=True), encoding="utf-8")
    counts = {s: {c: len(a) for c, a in per.items()} for s, per in data["factors"].items()}
    print("записано", TARGET, counts, data["weight_throw"])


if __name__ == "__main__":
    main(sys.argv[1])
