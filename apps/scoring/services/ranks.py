"""Разряды по ЕСК. С 02.10.2026 (постановление Минспорта № 37 от 12.08.2026) — ranks_2026.json
(tools/build_ranks_2026.py), до этой даты — старая ЕСК из судейского xlsm (ranks.json, tools/build_ranks.py);
вида, которого в старой таблице нет (60 м, шорт-трек), разряд берётся из новой.

Бег и ходьба: результат меньше или равен порогу. Прыжки и метания: больше или равен.
Высшее выполненное звание или разряд: МСМК, МС, КМС, 1, 2, 3, 1юн, 2юн, 3юн."""

import json
import re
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
    if group == "relay":                # эстафеты 4×100 и 4×400 — нормы есть только в старой ЕСК (судейский xlsm)
        m = re.match(r"^relay-4x(100|400)(-sh)?$", code)
        return f"4х{m.group(1)}" if m else None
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
    if key.startswith("4х"):            # в ЕСК 2026 норм эстафет нет: старые
        return _load(DATA).get("general", {}).get(sex, {}).get(key)
    return None


# Вес снаряда (кг) или высота барьеров (см) → возрастная группа, чей лист ЕСК для них (пост. №37, разд. 2.1).
# Нужен, когда вид идёт не со снарядом своей группы (поле CompetitionEvent.implement): например,
# юноши 2012–13 бегут 60 м с/б через 91,4 см — нормы «юн. 18 лет», а не 84 см.
IMPLEMENT_CATEGORY = {
    "M": {"диск": {2.0: "SEN", 1.75: "U20", 1.5: "U18", 1.0: "U14"},
          "молот": {7.26: "SEN", 6.0: "U20", 5.0: "U18", 4.0: "U16", 3.0: "U14"},
          "копье": {0.8: "SEN", 0.7: "U18", 0.6: "U16", 0.5: "U14"},
          "ядро": {7.26: "SEN", 6.0: "U20", 5.0: "U18", 4.0: "U16", 3.0: "U14"},
          "сб": {106.7: "SEN", 99.1: "U20", 91.4: "U18", 84.0: "U16"}},
    "F": {"диск": {1.0: "SEN", 0.75: "U14"},
          "молот": {4.0: "SEN", 3.0: "U18"},
          "копье": {0.6: "SEN", 0.5: "U18", 0.4: "U14"},
          "ядро": {4.0: "SEN", 3.0: "U18"},
          "сб": {84.0: "SEN", 76.2: "U18", 65.0: "U14"}},
}


def implement_category(key: str | None, sex: str, implement: str) -> str | None:
    """Группа, по чьим нормам считать разряд при снаряде вида «600 г», «1,5 кг», «91,4 см»; None — снаряд не распознан."""
    m = re.search(r"(\d+(?:[.,]\d+)?)\s*(кг|г|см)", implement or "")
    if not key or not m:
        return None
    value, unit = float(m.group(1).replace(",", ".")), m.group(2)
    kind = "сб" if key.endswith("сб") or key.endswith("сбшт") else key
    table = IMPLEMENT_CATEGORY.get(sex, {}).get(kind)
    if not table or (unit == "см") != (kind == "сб"):
        return None
    if unit == "г":
        value /= 1000
    best = min(table, key=lambda v: abs(v - value))
    return table[best] if abs(best - value) <= (1.5 if unit == "см" else 0.06) else None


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
    best = _rank_in(rows, value, field)
    if key.endswith("шт") and on is not None and on < ESK_2026_FROM:
        # до ЕСК 2026: шорт-трека в старой таблице нет — лучший из стадиона (старая) и шорт-трека (новая ЕСК)
        sh = next((t.get(s, {}).get(sex, {}).get(key) for t in [_load(DATA_2026)]
                   for s in (AGE_SHEET.get(age_category, "adult"), "general") if t.get(s, {}).get(sex, {}).get(key)), None)
        if sh:
            other = _rank_in(sh, value, field)
            if other and (not best or RANKS.index(other) < RANKS.index(best)):
                best = other
    return best


RANKS = ["МСМК", "МС", "КМС", "1", "2", "3", "1юн", "2юн", "3юн"]


def _rank_in(rows, value, field: bool) -> str:
    for rank, threshold in rows:  # от высшего к низшему
        limit = Decimal(str(threshold))
        if (value >= limit) if field else (value <= limit):
            return rank
    return ""
