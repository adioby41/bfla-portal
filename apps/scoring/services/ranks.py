"""Разряды по порогам из судейского xlsm (apps/scoring/data/ranks.json, собирается tools/build_ranks.py).

Бег и ходьба: результат меньше или равен порогу. Прыжки и метания: больше или равен.
Высшее выполненное звание или разряд: МСМК, МС, КМС, 1, 2, 3, 1юн, 2юн, 3юн."""

import json
from decimal import Decimal
from functools import lru_cache
from pathlib import Path

DATA = Path(__file__).resolve().parent.parent / "data" / "ranks.json"
FIELD_GROUPS = ("jump_h", "jump_v", "throw")
AGE_SHEET = {"SEN": "adult", "U23": "adult", "U20": "junior", "U18": "youth", "U16": "youth_young", "U14": "youth_young"}
FIELD_KEYS = {"high-jump": "высота", "pole-vault": "шест", "long-jump": "длина", "triple-jump": "тройной",
              "shot-put": "ядро", "discus": "диск", "javelin": "копье", "hammer": "молот"}
AGE_DEPENDENT = {"ядро", "диск", "копье", "молот"}


@lru_cache(maxsize=1)
def _table() -> dict:
    return json.loads(DATA.read_text(encoding="utf-8"))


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


def thresholds(key: str, sex: str, age_category: str) -> list[list] | None:
    sheet = AGE_SHEET.get(age_category, "adult") if key in AGE_DEPENDENT or "сб" in key else "general"
    return _table().get(sheet, {}).get(sex, {}).get(key)


def rank_for(key: str | None, sex: str, age_category: str, value: Decimal | None) -> str:
    """Разряд за результат (секунды или метры) или пустая строка."""
    if key is None or value is None:
        return ""
    rows = thresholds(key, sex, age_category)
    if not rows and "борье" in key:  # 5-борье и 7-борье в проекте ЕСК только как шорт-трек (и наоборот)
        rows = thresholds(key[:-2] if key.endswith("шт") else key + "шт", sex, age_category)
    if not rows:
        return ""
    field = key in FIELD_KEYS.values() or "борье" in key
    for rank, threshold in rows:  # от высшего к низшему
        limit = Decimal(str(threshold))
        if (value >= limit) if field else (value <= limit):
            return rank
    return ""
