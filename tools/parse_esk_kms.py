"""Нормы КМС, I-III и I-II юношеских разрядов по лёгкой атлетике из проекта ЕСК (таблица в docx).

Запуск: python tools/parse_esk_kms.py путь/к/файлу.docx
Результат: docs/sources/esk_2026_draft_kms_ranks.json (виды как в tools/build_ranks.py, секунды, метры, очки).
Колонки таблицы: КМС, I, II, III (муж, жен), I юн, II юн (юноши, девушки). Одна таблица для всех возрастов.
Явные опечатки (значение хуже следующего разряда) пропускаются и выводятся в anomalies."""

import json
import re
import sys
import zipfile
from decimal import Decimal
from pathlib import Path

TARGET = Path(__file__).resolve().parent.parent / "docs" / "sources" / "esk_2026_draft_kms_ranks.json"
RANKS = ["КМС", "1", "2", "3", "1юн", "2юн"]
FIELD = {"прыжок в высоту": "высота", "прыжок с шестом": "шест", "прыжок в длину": "длина",
         "тройной прыжок": "тройной", "толкание ядра": "ядро", "метание диска": "диск",
         "метание молота": "молот", "метание копья": "копье"}


def parse_value(text: str) -> Decimal | None:
    """«7,74», «1:05,24», «10.45,0» (10:45.0), «16:35,2», «53.24» → секунды, метры или очки."""
    text = re.sub(r"[​\s]", "", text)
    if not text:
        return None
    parts = [p for p in re.split(r"[.,:]", text) if p != ""]
    if not parts or not all(p.isdigit() for p in parts):
        return None
    if ":" in text:                       # м:сс,доля
        minutes, seconds = int(parts[0]), int(parts[1])
        frac = Decimal("0." + parts[2]) if len(parts) > 2 else Decimal(0)
        return Decimal(minutes * 60 + seconds) + frac
    if len(parts) == 3:                   # м.сс,доля
        return Decimal(int(parts[0]) * 60 + int(parts[1])) + Decimal("0." + parts[2])
    if len(parts) == 2:
        return Decimal(f"{parts[0]}.{parts[1]}")
    return Decimal(parts[0])


def row_key(name: str) -> tuple[str | None, str | None]:
    """(ключ вида, пол, к которому относится строка или None для обоих)."""
    n = re.sub(r"[​\s]+", " ", name.lower()).strip()
    short = "шорт" in n
    sh = "шт" if short else ""
    if re.match(r"60\s?м", n):   # 60 м и 60 м с/б бывают только в помещении: один ключ с нормами МСМК и МС
        sh = ""
    for label, key in FIELD.items():
        if n.startswith(label):
            return key, None
    m = re.match(r"(\d+)\s?м\s?/\s?б", n)
    if m:
        return f"{m.group(1)}сб{sh}", None
    m = re.match(r"(\d+)\s?м\s?/\s?п", n)
    if m:
        return f"{m.group(1)}сп{sh}", None
    m = re.match(r"(\d+)\s?м\b", n)
    if m:
        return f"{m.group(1)}{sh}", None
    if n.startswith("10-борье"):
        return "10борье", "M"
    if n.startswith("7-борье в закрытых"):
        return "7борьешт", "M"
    if n.startswith("7-борье"):
        return "7борье", "F"
    if n.startswith("5-борье"):
        return "5борьешт", "F"
    return None, None


def table_rows(docx: Path) -> list[list[str]]:
    xml = zipfile.ZipFile(docx).read("word/document.xml").decode("utf-8")
    rows = []
    for tr in re.findall(r"<w:tr[ >].*?</w:tr>", xml, re.S):
        cells = re.findall(r"<w:tc>.*?</w:tc>", tr, re.S)
        rows.append([re.sub(r"<[^>]+>", "", re.sub(r"</w:p>", "/", c)).strip("/ ") for c in cells])
    return rows


def main(path: str):
    data: dict[str, dict] = {"M": {}, "F": {}}
    anomalies = []
    for cells in table_rows(Path(path)):
        key, only_sex = row_key(cells[0])
        values = [parse_value(c) for c in cells[1:13]]
        if key is None or len(cells) < 13:
            continue
        # колонки: КМС м, ж, I м, ж, II м, ж, III м, ж, I юн ю, д, II юн ю, д
        by_sex = {"M": {}, "F": {}}
        for i, rank in enumerate(RANKS):
            by_sex["M"][rank] = values[2 * i]
            by_sex["F"][rank] = values[2 * i + 1]
        for sex in ("M", "F"):
            if only_sex and sex != only_sex:
                continue
            higher = key in FIELD.values() or "борье" in key
            kept, previous = {}, None
            for rank in RANKS:
                value = by_sex[sex][rank]
                if value is None:
                    continue
                # каждый следующий разряд легче предыдущего: по времени больше, по метрам и очкам меньше
                if previous is not None and ((value >= previous) if higher else (value <= previous)):
                    anomalies.append(f"{key} {sex} {rank}: {value} (предыдущий {previous}), пропущено")
                    continue
                kept[rank] = float(value)
                previous = value
            if kept:
                data[sex][key] = kept
    TARGET.write_text(json.dumps({"ranks": data, "anomalies": anomalies}, ensure_ascii=False, indent=1), encoding="utf-8")
    print({s: len(v) for s, v in data.items()}, anomalies)


if __name__ == "__main__":
    main(sys.argv[1])
