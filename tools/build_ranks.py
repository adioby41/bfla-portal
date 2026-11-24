"""Выгрузка порогов разрядов из судейского xlsm в apps/scoring/data/ranks.json.

Запуск: python tools/build_ranks.py
Листы «разряды общие» (бег, ходьба, прыжки), «разряды взрослые / юниоры / юноши / мл юноши»
(барьеры и метания). Блок мужчин с первой строки, блок женщин со строки 17.

Это старая ЕСК (до 02.10.2026). Новая — tools/build_ranks_2026.py. Видов, которых нет в xlsm
(60 м, шорт-трек и т. п.), разряд берётся из новой таблицы.

Устройство листа: на каждый вид две колонки (значение, разряд).
Бег и ходьба: разряд стоит на строку выше своего значения (МСМК у 10.25, а не у 9).
Прыжки и метания: значение и разряд в одной строке, по возрастанию. Высота и шест в сантиметрах,
в json всё в секундах и метрах."""

import json
import re
from decimal import Decimal
from pathlib import Path

import openpyxl

ROOT = Path(__file__).resolve().parent.parent
SOURCE = ROOT / "docs" / "sources" / "sudeyskiy_excel_chempionat_RB_2026.xlsm"
TARGET = ROOT / "apps" / "scoring" / "data" / "ranks.json"

SHEETS = {"general": "разряды общие", "adult": "разряды взрослые", "junior": "разряды юниоры",
          "youth": "разряды юноши", "youth_young": "разряды мл юноши"}
FIELD = {"высота", "шест", "длина", "тройной", "ядро", "диск", "копье", "молот"}
CM = {"высота", "шест"}
SKIP = {"4х100", "4х400", "100+200+300+400"}
DRAFT = ROOT / "docs" / "sources" / "esk_2026_draft_mcmk_ms.json"
DRAFT_KMS = ROOT / "docs" / "sources" / "esk_2026_draft_kms_ranks.json"
LOWER_RANKS = ["КМС", "1", "2", "3", "1юн", "2юн", "3юн"]
RANK_ORDER = ["МСМК", "МС", "КМС", "1", "2", "3", "1юн", "2юн", "3юн"]
AGE_SHEETS = ["adult", "junior", "youth", "youth_young"]
AGE_DEPENDENT = {"ядро", "диск", "копье", "молот"}
RANK_CODES = {"МСМК", "МС", "КМС", "1", "2", "3", "1юн", "2юн", "3юн"}


def norm_event(name) -> str:
    key = re.sub(r"[\s/]", "", str(name)).lower().replace("100б", "100сб")
    return re.sub(r"^(\d+)кмсх$", lambda m: f"{int(m.group(1)) * 1000}сх", key)  # 20кмсх → 20000сх


def norm_rank(value) -> str:
    text = str(value).strip().replace(" ", "")
    if text.endswith(".0"):
        text = text[:-2]
    return text


def to_number(value) -> Decimal | None:
    """10.25, «1.23,35» (1:23.35), «4.00,00», «1:22.31» (ч:мин.сек) → секунды или метры."""
    if value is None:
        return None
    if isinstance(value, (int, float)):
        return Decimal(str(value))
    text = str(value).strip()
    if not text:
        return None
    if ":" in text:
        h, rest = text.split(":", 1)
        minutes, seconds = rest.split(".")
        return Decimal(int(h) * 3600 + int(minutes) * 60 + int(seconds))
    if "," in text:
        main, hundredths = text.split(",")
        parts = main.split(".")
        minutes = int(parts[0]) if len(parts) > 1 else 0
        seconds = int(parts[-1])
        return Decimal(minutes * 60 + seconds) + Decimal(hundredths) / 100
    try:
        return Decimal(text)
    except Exception:
        return None


def read_block(rows, header_row: int) -> dict[str, list[list]]:
    result = {}
    header = rows[header_row]
    for col, name in enumerate(header):
        if name is None or not str(name).strip() or col % 2:
            continue
        event = norm_event(name)
        if event in SKIP:
            continue
        pairs = []
        data = rows[header_row + 1: header_row + 13]
        if event in FIELD:
            for row in data:
                if col + 1 >= len(row):
                    continue
                rank, value = norm_rank(row[col + 1]), to_number(row[col])
                if rank in RANK_CODES and value is not None:
                    pairs.append([rank, value / 100 if event in CM else value])
            pairs.sort(key=lambda p: p[1], reverse=True)   # лучший разряд первым
        else:
            for r, row in enumerate(data[:-1]):
                if col + 1 >= len(row):
                    continue
                rank, value = norm_rank(row[col + 1]), to_number(data[r + 1][col])
                if rank in RANK_CODES and value is not None:
                    pairs.append([rank, value])
            pairs.sort(key=lambda p: p[1])
        result[event] = [[rank, float(value)] for rank, value in pairs]
    return result


def is_higher_better(key: str) -> bool:
    return key in FIELD or "борье" in key


def merge_draft(data: dict) -> None:
    """МСМК и МС по проекту ЕСК 2026 заменяют старые, недостающие виды добавляются."""
    draft = json.loads(DRAFT.read_text(encoding="utf-8"))
    for sex, events in draft.items():
        for key, norms in events.items():
            age_dependent = key in AGE_DEPENDENT or "сб" in key
            sheet = data["adult" if age_dependent else "general"][sex]
            rows = {rank: value for rank, value in sheet.get(key, [])}
            for rank, value in norms.items():
                if value is None:
                    rows.pop(rank, None)
                else:
                    rows[rank] = value
            order = ["МСМК", "МС", "КМС", "1", "2", "3", "1юн", "2юн", "3юн"]
            ranked = [[rank, rows[rank]] for rank in order if rank in rows]
            if ranked:
                sheet[key] = ranked


def merge_kms(data: dict) -> None:
    """КМС, I-III и юношеские по проекту ЕСК заменяют старые. Одна таблица для всех возрастов."""
    draft = json.loads(DRAFT_KMS.read_text(encoding="utf-8"))["ranks"]
    for sex, events in draft.items():
        for key, norms in events.items():
            age_dependent = key in AGE_DEPENDENT or "сб" in key
            for sheet_name in (AGE_SHEETS if age_dependent else ["general"]):
                sheet = data[sheet_name][sex]
                rows = {rank: value for rank, value in sheet.get(key, []) if rank not in LOWER_RANKS}
                rows.update(norms)
                sheet[key] = [[rank, rows[rank]] for rank in RANK_ORDER if rank in rows]


def main():
    wb = openpyxl.load_workbook(SOURCE, read_only=True, data_only=True)
    data = {}
    for key, sheet in SHEETS.items():
        rows = [list(r) for r in wb[sheet].iter_rows(values_only=True)]
        men_header = 0
        women_header = next(i for i in range(14, len(rows)) if rows[i][0] not in (None, "Женщины"))
        data[key] = {"M": read_block(rows, men_header), "F": read_block(rows, women_header)}
    # Проекты ЕСК больше не подмешиваются: до 02.10.2026 действует старая ЕСК (этот xlsm),
    # с 02.10.2026 — ranks_2026.json (tools/build_ranks_2026.py). Таблица КМС из «проекта» оказалась
    # таблицей для спорта глухих.
    TARGET.parent.mkdir(parents=True, exist_ok=True)
    TARGET.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    print("ok", {k: {s: len(v) for s, v in d.items()} for k, d in data.items()})


if __name__ == "__main__":
    main()
