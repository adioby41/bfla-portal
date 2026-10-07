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
    """Ключ вида в таблице порогов или None, если разрядов по виду нет (эстафеты, многоборья, шорт-трек)."""
    if short_track:
        return None
    if code in FIELD_KEYS:
        return FIELD_KEYS[code]
    if not distance:
        return None
    if group == "run":
        return str(distance)
    if group == "hurdles":
        return f"{distance}сб"
    if group == "steeple":
        return f"{distance}сп"
    if group == "walk":
        return f"{distance // 1000}кмсх" if distance >= 20000 else f"{distance}сх"
    return None


def thresholds(key: str, sex: str, age_category: str) -> list[list] | None:
    sheet = AGE_SHEET.get(age_category, "adult") if key in AGE_DEPENDENT or key.endswith("сб") else "general"
    return _table().get(sheet, {}).get(sex, {}).get(key)


def rank_for(key: str | None, sex: str, age_category: str, value: Decimal | None) -> str:
    """Разряд за результат (секунды или метры) или пустая строка."""
    if key is None or value is None:
        return ""
    rows = thresholds(key, sex, age_category)
    if not rows:
        return ""
    field = key in FIELD_KEYS.values()
    for rank, threshold in rows:  # от высшего к низшему
        limit = Decimal(str(threshold))
        if (value >= limit) if field else (value <= limit):
            return rank
    return ""
