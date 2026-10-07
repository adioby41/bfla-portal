"""Нормы МСМК и МС по лёгкой атлетике из проекта постановления Минспорта РБ о корректировке ЕСК (25.06.2026).

Запуск: python tools/parse_esk_draft.py путь/к/файлу.doc
Нужен antiword (текст из .doc). Результат: docs/sources/esk_2026_draft_mcmk_ms.json.
Ключи видов те же, что в tools/build_ranks.py: «100», «110сб», «3000сп», «20000сх», «длина», «10борье»,
у шорт-трека в конце «шт». Значения в секундах, метрах, очках. Для видов с ручным и автоматическим
хронометражем берётся автоматический (на соревнованиях время идёт с финиш-камеры)."""

import json
import re
import subprocess
import sys
from decimal import Decimal
from pathlib import Path

TARGET = Path(__file__).resolve().parent.parent / "docs" / "sources" / "esk_2026_draft_mcmk_ms.json"
FIELD = {"прыжок в высоту": "высота", "прыжок с шестом": "шест", "прыжок в длину": "длина",
         "тройной прыжок": "тройной", "метание диска": "диск", "метание молота": "молот",
         "метание копья": "копье", "толкание ядра": "ядро"}


def parse_value(text: str) -> Decimal | None:
    """«10,24» → 10.24 с; «3.03,34» → 183.34; «1:22.30,0» → 4950; «1:29,00,0» → 5340; «2,28» → 2.28 м."""
    text = text.strip().replace(";", ",")
    if not text or text == "-":
        return None
    parts = [p for p in re.split(r"[.,:]", text) if p != ""]
    if not all(p.isdigit() for p in parts):
        return None
    if ":" in text:   # ч:мин.сек,доля
        h, m, s = (int(x) for x in parts[:3])
        frac = Decimal("0." + parts[3]) if len(parts) > 3 else Decimal(0)
        return Decimal(h * 3600 + m * 60 + s) + frac
    if len(parts) == 3:  # мин.сек,доля
        return Decimal(int(parts[0]) * 60 + int(parts[1])) + Decimal("0." + parts[2])
    if len(parts) == 2:  # сек,доля или метры, или очки
        return Decimal(f"{parts[0]}.{parts[1]}")
    return Decimal(parts[0])


def item_key(name: str, short: bool) -> str | None:
    name = re.sub(r"\s+", " ", name.lower()).strip()
    sh = "шт" if short else ""
    for label, key in FIELD.items():
        if name.startswith(label):
            return key
    m = re.match(r"барьерный бег (\d+) м", name)
    if m:
        return f"{m.group(1)}сб{sh}"
    m = re.match(r"бег с препятствиями (\d+) м", name)
    if m:
        return f"{m.group(1)}сп{sh}"
    m = re.match(r"бег (\d[\d ]*) м$", name) or re.match(r"бег (\d[\d ]*) м ", name)
    if m:
        return f"{m.group(1).replace(' ', '')}{sh}"
    m = re.match(r"ходьба (\d+(?:,\d+)?) (км|м)", name)
    if m:
        distance = Decimal(m.group(1).replace(",", ".")) * (1000 if m.group(2) == "км" else 1)
        return f"{int(distance)}сх{sh}"
    m = re.match(r"(\d+)-борье", name)
    if m:
        return f"{m.group(1)}борье{sh}"
    return None


def parse_table(lines: list[str]) -> dict[str, dict[str, float | None]]:
    items: list[list[list[str]]] = []
    for line in lines:
        if not line.startswith("|"):
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if cells and cells[0].isdigit():
            items.append([cells])
        elif items and cells and cells[0] == "":
            items[-1].append(cells)
    result = {}
    for rows in items:
        short = any("шорт-тр" in c.lower() for row in rows for c in row)
        name = " ".join(row[1] for row in rows if len(row) > 1 and row[1])
        key = item_key(name, short)
        if key is None:
            continue
        # значения в последних двух колонках; строки с «автохроном» главнее ручных
        candidates = []
        for row in rows:
            if len(row) < 5:
                continue
            mcmk, ms = parse_value(row[-2]), parse_value(row[-1])
            if mcmk is None and ms is None:
                continue
            auto = any("автохр" in c.lower() for c in row)
            candidates.append((auto, mcmk, ms))
        if not candidates:
            continue
        candidates.sort(key=lambda c: c[0], reverse=True)
        _, mcmk, ms = candidates[0]
        result[key] = {"МСМК": float(mcmk) if mcmk is not None else None, "МС": float(ms) if ms is not None else None}
    return result


def main(path: str):
    source = Path(path)
    text = source.read_text(encoding="utf-8") if source.suffix == ".txt" else subprocess.run(
        ["antiword", "-m", "UTF-8.txt", "-w", "0", str(source)], capture_output=True, check=True).stdout.decode("utf-8")
    lines = text.splitlines()
    start = next(i for i, line in enumerate(lines) if line.startswith("      Спортивные звания МСМК и МС за места"))
    men = next(i for i in range(start, len(lines)) if lines[i].strip() == "Мужчины")
    women = next(i for i in range(men, len(lines)) if lines[i].strip() == "Женщины")
    end = next(i for i in range(women, len(lines)) if lines[i].strip() == "Смешанные эстафеты")
    data = {"M": parse_table(lines[men:women]), "F": parse_table(lines[women:end])}
    TARGET.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    print({sex: len(v) for sex, v in data.items()})


if __name__ == "__main__":
    main(sys.argv[1])
