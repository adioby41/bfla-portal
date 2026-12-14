"""Чемпионаты ветеранов (masters) по правилам World Masters Athletics.

Как в протоколах чемпионатов РБ среди ветеранов 2026 (зал 28.02, стадион 27–28.06):
  * возрастная группа по 5 лет (М35-39, Ж40-44 …) по полным годам на день старта вида; моложе минимального
    возраста (обычно 35) — вне конкурса, группа М30-34 и младше пишется, место «в/к»;
  * места даются внутри группы, один финал на вид;
  * коэффициент WMA 2023 (Appendix B, однолетние таблицы) по полу, году возраста и виду: время × коэффициент,
    прыжки и метания × коэффициент — «абсолютный результат», по нему «место в абсолюте» по всему виду;
  * командный зачёт: очки World Athletics (таблицы 2025, в зале — шорт-трек) за абсолютный результат,
    в зачёт идут N лучших результатов мужчин и M лучших женщин команды (2026: 5 и 3);
  * снаряды и барьеры — по группе (WMA).

Здесь только чистые функции; данные коэффициентов — apps/scoring/data/wma_2023.json (собирает
tools/build_wma_factors.py из PDF Appendix B)."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from functools import lru_cache
from pathlib import Path

DATA = Path(__file__).resolve().parent.parent / "data" / "wma_2023.json"
STEP = 5
SEX_LETTER = {"M": "М", "F": "Ж"}


# ─── возраст и группа ───────────────────────────────────────────────────────────────────────────────

def age_on(birth: date | None, day: date) -> int | None:
    """Полных лет на день старта (WMA: возраст в день соревнования)."""
    if birth is None or birth.year <= 1900:
        return None
    return day.year - birth.year - ((day.month, day.day) < (birth.month, birth.day))


@dataclass(frozen=True)
class AgeGroup:
    sex: str
    low: int
    high: int | None          # None — открытая сверху (не бывает в 2026, оставлено на 100+)
    out_of_competition: bool

    @property
    def label(self) -> str:
        """«М35-39», «Ж90-94»."""
        letter = SEX_LETTER.get(self.sex, self.sex)
        return f"{letter}{self.low}-{self.high}" if self.high is not None else f"{letter}{self.low}+"

    @property
    def title(self) -> str:
        """Заголовок группы в протоколе: «Возрастная группа 35-39», вне конкурса с пометкой."""
        span = f"{self.low}-{self.high}" if self.high is not None else f"{self.low}+"
        return f"Возрастная группа {span}" + (" (Вне конкурса)" if self.out_of_competition else "")

    @property
    def key(self) -> tuple:
        return (self.out_of_competition is False, self.low)


def age_group(sex: str, age: int | None, min_age: int = 35) -> AgeGroup | None:
    """Группа по 5 лет: 35 → 35-39, 31 → 30-34 (вне конкурса при min_age 35), 19 → 15-19."""
    if age is None:
        return None
    low = age // STEP * STEP
    return AgeGroup(sex=sex, low=low, high=low + STEP - 1, out_of_competition=age < min_age)


# ─── коэффициенты WMA ───────────────────────────────────────────────────────────────────────────────

@lru_cache(maxsize=1)
def _factors() -> dict:
    if not DATA.exists():
        return {}
    raw = json.loads(DATA.read_text(encoding="utf-8"))
    return {(sex, code): {int(a): Decimal(str(f)) for a, f in ages.items()}
            for sex, per in raw.get("factors", {}).items() for code, ages in per.items()}


# Виды портала → колонка таблицы WMA. Шорт-трек и стадион считаются одной колонкой (так в протоколах 2026).
WALK = {"walk-3km": "walk-3000", "walk-3000": "walk-3000", "walk-5km": "walk-5000", "walk-5000": "walk-5000",
        "walk-10km": "walk-10000", "walk-10000": "walk-10000", "walk-20km": "walk-20000", "walk-20000": "walk-20000"}


def factor_code(code: str) -> str:
    code = code.removesuffix("-sh")
    if code in WALK:
        return WALK[code]
    if code == "hurdles-60":
        return code
    if code.startswith("hurdles-"):
        dist = int(code.split("-")[1]) if code.split("-")[1].isdigit() else 0
        return "hurdles-short" if dist <= 110 else "hurdles-long"
    if code.startswith("steeple-"):
        return "steeple"
    return code


def factor(sex: str, code: str, age: int | None) -> Decimal | None:
    """Коэффициент WMA 2023 на год возраста. Моложе таблицы (до 30) — 1. Нет вида в таблице — None."""
    if age is None:
        return None
    ages = _factors().get((sex, factor_code(code)))
    if not ages:
        return None
    if age in ages:
        return ages[age]
    if age < min(ages):
        return Decimal(1)
    return ages[max(ages)] if age > max(ages) else None


def has_factors() -> bool:
    return bool(_factors())


def age_graded(value: Decimal | None, coef: Decimal | None, lower_is_better: bool, unit_step: Decimal) -> Decimal | None:
    """Абсолютный результат: результат × коэффициент, обычное округление до шага результата
    (сотые секунды, сантиметры). Как в протоколах 2026: 8.28 × 0,8556 = 7.08; 10.24 × 1,0338 = 10.59;
    1.65 × 1,2456 = 2.06."""
    if value is None or coef is None:
        return None
    return (Decimal(value) * coef).quantize(unit_step, rounding=ROUND_HALF_UP)


# ─── места ──────────────────────────────────────────────────────────────────────────────────────────

@dataclass
class Line:
    """Результат участника вида для протокола ветеранов."""
    key: object
    sex: str
    birth: date | None
    value: Decimal | None          # None — нет результата (DNS, DNF, DQ, NM)
    team: str = ""
    order: int = 0                 # место по правилам вида (равенство в технике по попыткам и т.п.); 0 — нет
    age: int | None = None
    group: AgeGroup | None = None
    coef: Decimal | None = None
    graded: Decimal | None = None
    place: int | None = None       # место в группе
    abs_place: int | None = None   # место в абсолюте


def _rank(lines: list[Line], by, lower: bool) -> dict[int, int]:
    """Места по значению: равные значения — одно место (1, 2, 2, 4)."""
    with_value = [ln for ln in lines if by(ln) is not None]
    with_value.sort(key=lambda ln: by(ln) if lower else -by(ln))
    out, prev, prev_place = {}, None, 0
    for n, ln in enumerate(with_value, 1):
        cur = by(ln)
        place = prev_place if prev is not None and cur == prev else n
        out[id(ln)] = place
        prev, prev_place = cur, place
    return out


def rank_lines(lines: list[Line], day: date, code: str, lower_is_better: bool, unit_step: Decimal,
               min_age: int = 35) -> list[Line]:
    """Группа, коэффициент, абсолютный результат, место в группе и в абсолюте. Вне конкурса места не занимают
    (в протоколе «в/к»). Порядок вывода: группы по возрасту (вне конкурса первыми, как в протоколах 2026),
    внутри — по месту, без результата в конце."""
    for ln in lines:
        ln.age = age_on(ln.birth, day)
        ln.group = age_group(ln.sex, ln.age, min_age)
        ln.coef = factor(ln.sex, code, ln.age)
        ln.graded = age_graded(ln.value, ln.coef, lower_is_better, unit_step)
    competing = [ln for ln in lines if ln.group is not None and not ln.group.out_of_competition]
    groups: dict[tuple, list[Line]] = {}
    for ln in competing:
        groups.setdefault((ln.group.sex, ln.group.low), []).append(ln)
    for members in groups.values():
        # место в группе — по порядку итогового протокола вида (там уже равенство по попыткам, тысячные и т.п.)
        if all(ln.order or ln.value is None for ln in members):
            places = _rank(members, lambda x: x.order if x.value is not None and x.order else None, True)
        else:
            places = _rank(members, lambda x: x.value, lower_is_better)
        for ln in members:
            ln.place = places.get(id(ln))
    abs_places = _rank(competing, lambda x: x.graded, lower_is_better)
    for ln in competing:
        ln.abs_place = abs_places.get(id(ln))
    return sorted(lines, key=lambda ln: (
        ln.group is None, 0 if ln.group and ln.group.out_of_competition else 1, ln.group.low if ln.group else 0,
        ln.place is None, ln.place or 0, ln.value is None))


# ─── снаряды и барьеры по группам (WMA) ─────────────────────────────────────────────────────────────
# (нижний возраст группы, вес/высота). Берётся последняя строка с возрастом не больше возраста участника.

IMPLEMENTS = {
    ("M", "shot-put"): [(0, "7,26 кг"), (50, "6 кг"), (60, "5 кг"), (70, "4 кг"), (80, "3 кг")],
    ("M", "hammer"): [(0, "7,26 кг"), (50, "6 кг"), (60, "5 кг"), (70, "4 кг"), (80, "3 кг")],
    ("M", "weight-throw"): [(0, "15,88 кг"), (50, "11,34 кг"), (60, "9,08 кг"), (70, "7,26 кг"), (80, "5,45 кг")],
    ("M", "discus"): [(0, "2 кг"), (50, "1,5 кг"), (60, "1 кг")],
    ("M", "javelin"): [(0, "800 г"), (50, "700 г"), (60, "600 г"), (70, "500 г"), (80, "400 г")],
    ("F", "shot-put"): [(0, "4 кг"), (50, "3 кг"), (75, "2 кг")],
    ("F", "hammer"): [(0, "4 кг"), (50, "3 кг"), (75, "2 кг")],
    ("F", "weight-throw"): [(0, "9,08 кг"), (50, "7,26 кг"), (60, "5,45 кг"), (75, "4 кг")],   # WMA Appendix A
    ("F", "discus"): [(0, "1 кг"), (75, "0,75 кг")],
    ("F", "javelin"): [(0, "600 г"), (50, "500 г"), (75, "400 г")],
    # барьеры (WMA Rules of Competition 2026, Appendix A, с 1.01.2026): дистанция и высота по группе;
    # в зале у всех 60 м (implement() подставляет «60 м»)
    ("M", "hurdles-short"): [(0, "110 м, 99,1 см"), (50, "100 м, 91,4 см"), (60, "100 м, 84 см"),
                             (70, "80 м, 76,2 см"), (80, "80 м, 68,6 см")],
    ("F", "hurdles-short"): [(0, "100 м, 84 см"), (40, "80 м, 76,2 см"), (60, "80 м, 68,6 см")],
    ("M", "hurdles-long"): [(0, "400 м, 91,4 см"), (50, "400 м, 84 см"), (60, "300 м, 76,2 см"),
                            (70, "300 м, 68,6 см"), (80, "200 м, 68,6 см")],
    ("F", "hurdles-long"): [(0, "400 м, 76,2 см"), (50, "300 м, 76,2 см"), (60, "300 м, 68,6 см"),
                            (70, "200 м, 68,6 см")],
    ("M", "steeple"): [(0, "3000 м, 83,8 см"), (60, "2000 м, 76,2 см")],
    ("F", "steeple"): [(0, "2000 м, 76,2 см")],
}
INDOOR_SHORT_HURDLES = {"110 м": "60 м", "100 м": "60 м", "80 м": "60 м"}


def implement(sex: str, code: str, age: int | None, indoor: bool = False) -> str:
    """Снаряд или барьеры группы участника: «5 кг», «800 г», «60 м, 84 см». Пусто — вид без снаряда."""
    if age is None:
        return ""
    key = "hurdles-short" if factor_code(code) == "hurdles-60" else factor_code(code)
    rows = IMPLEMENTS.get((sex, key))
    if not rows:
        return ""
    text = next((t for low, t in reversed(rows) if age >= low), "")
    if indoor and factor_code(code) in ("hurdles-short", "hurdles-60") and ", " in text:
        dist, height = text.split(", ")
        text = f"{INDOOR_SHORT_HURDLES.get(dist, dist)}, {height}"
    return text


IMPLEMENT_WORD = {"hurdles-60": "барьеры", "steeple": "барьеры", "shot-put": "ядро", "hammer": "молот", "weight-throw": "вес", "discus": "диск", "javelin": "копьё",
                  "hurdles-short": "барьеры", "hurdles-long": "барьеры"}


def implement_title(sex: str, code: str, age: int | None, indoor: bool = False) -> str:
    """Для заголовка группы: «ядро 5 кг», «барьеры 60 м, 84 см»."""
    text = implement(sex, code, age, indoor)
    return f"{IMPLEMENT_WORD.get(factor_code(code), 'снаряд')} {text}" if text else ""


# ─── командный зачёт ────────────────────────────────────────────────────────────────────────────────

@dataclass
class Scored:
    key: object
    team: str
    sex: str
    points: int


@dataclass
class TeamRow:
    team: str
    men: int = 0
    women: int = 0
    counted: list[Scored] = field(default_factory=list)
    place: int | None = None

    @property
    def total(self) -> int:
        return self.men + self.women


def team_standings(results: list[Scored], best_men: int = 5, best_women: int = 3) -> list[TeamRow]:
    """Сумма best_men лучших очков мужчин и best_women лучших женщин команды. Без команды очки не идут.
    Равенство суммы — одно место."""
    teams: dict[str, TeamRow] = {}
    by: dict[tuple[str, str], list[Scored]] = {}
    for r in results:
        if r.team and r.points > 0:
            by.setdefault((r.team, r.sex), []).append(r)
    for (team, sex), rows in by.items():
        best = sorted(rows, key=lambda r: -r.points)[: best_men if sex == "M" else best_women]
        row = teams.setdefault(team, TeamRow(team))
        if sex == "M":
            row.men += sum(r.points for r in best)
        else:
            row.women += sum(r.points for r in best)
        row.counted += best
    out = sorted(teams.values(), key=lambda t: (-t.total, t.team))
    prev, place = None, 0
    for n, t in enumerate(out, 1):
        place = place if prev == t.total else n
        t.place, prev = place, t.total
    return out


# ─── очки за метание веса ───────────────────────────────────────────────────────────────────────────
# В таблицах World Athletics метания веса нет. WMA (Appendix B, многоборье ветеранов) считает его формулой
# IAAF для технических видов: очки = A·(M − B)^C, M — абсолютный результат в метрах, дробная часть отбрасывается.

def _weight_params() -> dict:
    if not DATA.exists():
        return {}
    raw = json.loads(DATA.read_text(encoding="utf-8"))
    return raw.get("weight_throw", {})


def weight_points(sex: str, mark: Decimal | None) -> int:
    p = _weight_params().get(sex)
    if not p or mark is None:
        return 0
    m = float(mark)
    if m <= p["B"]:
        return 0
    return int(p["A"] * (m - p["B"]) ** p["C"])
