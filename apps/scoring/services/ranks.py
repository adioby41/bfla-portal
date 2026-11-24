"""Разряды по ЕСК. С 02.10.2026 (постановление Минспорта № 37 от 12.08.2026) — ranks_2026.json
(tools/build_ranks_2026.py), до этой даты — старая ЕСК из судейского xlsm (ranks.json, tools/build_ranks.py);
вида, которого в старой таблице нет (60 м, шорт-трек), разряд берётся из новой.

Бег и ходьба: результат меньше или равен порогу. Прыжки и метания: больше или равен.
Высшее выполненное звание или разряд: МСМК, МС, КМС, 1, 2, 3, 1юн, 2юн, 3юн."""

import json
from datetime import date
from decimal import Decimal
from functools import lru_cache
from pathlib import Path

DATA = Path(__file__).resolve().parent.parent / "data" / "ranks.json"
DATA_2026 = DATA.with_name("ranks_2026.json")
ESK_2026_FROM = date(2026, 10, 2)
FIELD_GROUPS = ("jump_h", "jump_v", "throw")
AGE_SHEET = {"SEN": "adult", "U23": "adult", "U20": "junior", "U18": "youth", "U16": "youth_young", "U14": "u14"}
FIELD_KEYS = {"high-jump": "высота", "pole-vault": "шест", "long-jump": "длина", "triple-jump": "тройной",
              "shot-put": "ядро", "discus": "диск", "javelin": "копье", "hammer": "молот"}
AGE_DEPENDENT = {"ядро", "диск", "копье", "молот"}


@lru_cache(maxsize=2)
def _load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _tables(on: date | None) -> list[dict]:
    """Таблицы по порядку поиска: для старта до 02.10.2026 сначала старая ЕСК."""
    new = _load(DATA_2026)
    return [new] if on is None or on >= ESK_2026_FROM else [_load(DATA), new]


def event_key(code: str, group: str, distance: int | None, short_track: bool = False) -> str | None:
    """Ключ вида в таблице порогов или None, если разрядов по виду нет (эстафеты, шоссе, многоборья без норм).
    У шорт-трека в конце «шт»."""
    sh = "шт" if short_track else ""
    if code in FIELD_KEYS:
        return FIELD_KEYS[code]
    if code.startswith("combined-"):
        n = code.split("-")[1]
        return f"{n}борье{'шт' if code.endswith('-sh') or short_track else ''}"
    if not distance:
        return None
    if group == "run":
        return f"{distance}{sh}"
    if group == "hurdles":
        return f"{distance}сб{sh}"
    if group == "steeple":
        return f"{distance}сп{sh}"
    if group == "walk":
        return f"{distance}сх{sh}"
    return None


def thresholds(key: str, sex: str, age_category: str, on: date | None = None) -> list[list] | None:
    """Пороги вида: лист возраста (снаряд, барьеры, многоборье), иначе общий; в помещении нет норм — стадион."""
    age = AGE_SHEET.get(age_category, "adult")
    keys = [key] + ([key[:-2]] if key.endswith("шт") else [])
    for table in _tables(on):
        for k in keys:
            for sheet in (age, "youth_young" if age == "u14" else None, "general"):
                rows = table.get(sheet or "", {}).get(sex, {}).get(k)
                if rows:
                    return rows
    return None


def rank_for(key: str | None, sex: str, age_category: str, value: Decimal | None, on: date | None = None) -> str:
    """Разряд за результат (секунды, метры или очки) по ЕСК на дату старта `on` (None — действующая)."""
    if key is None or value is None:
        return ""
    rows = thresholds(key, sex, age_category, on)
    if not rows and "борье" in key and not key.endswith("шт"):  # 5-борье/7-борье бывают только в помещении
        rows = thresholds(key + "шт", sex, age_category, on)
    if not rows:
        return ""
    field = key in FIELD_KEYS.values() or "борье" in key
    for rank, threshold in rows:  # от высшего к низшему
        limit = Decimal(str(threshold))
        if (value >= limit) if field else (value <= limit):
            return rank
    return ""
