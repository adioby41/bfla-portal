"""Прогноз результатов кандидатов в сборную (направление 5 плана ИИ в БФЛА, 09.12.2026).

Что прогнозируем: лучший результат спортсмена в виде в целевом сезоне (СБ), по СБ прошлого сезона.
Как: смотрим, как менялся СБ за год у всех похожих спортсменов в истории базы с 2010 года — та же группа видов,
тот же возраст, такой же отрыв СБ от ЛР и такая же динамика за прошлый год. Медиана этих изменений — ожидаемый
результат, 10-й и 90-й процентили — диапазон, доля случаев лучше норматива — вероятность его выполнить.
Модель без «чёрного ящика»: каждый прогноз можно объяснить тренеру одной фразой.

Точность проверяется честно: для каждого прошлого сезона модель учится только на годах до него
и сравнивается с правилом «результат = СБ прошлого сезона».

Правила результатов как у всей аналитики: без ручного времени и попутного ветра больше +2,0;
снаряды и высоты барьеров — отдельными рядами (результат с другим снарядом не сравнивается)."""

from __future__ import annotations

import math
from collections import defaultdict
from dataclasses import dataclass
from datetime import date

from .services import FIRST_FULL_SEASON, cached

MIN_CELL = 40              # меньше похожих случаев — берём более общую группу
MAX_CHANGE = 25.0          # изменение больше 25% за год — почти всегда ошибка в данных, в обучение не берём
Q_LO, Q_HI = 0.10, 0.90    # широкий диапазон: 80% похожих случаев
Q50_LO, Q50_HI = 0.25, 0.75  # вероятный диапазон: половина похожих случаев
NEAR_STANDARD = 3.0        # «близок к нормативу»: прогноз хуже норматива не больше чем на 3%


# --- Чистые функции (тесты без базы) ---------------------------------------------------------------------------------

def family(group: str, distance_m: int | None) -> str:
    """Группа видов с похожей динамикой: спринт, выносливость, прыжки, вертикальные прыжки, метания, многоборье."""
    if group in ("run", "hurdles"):
        return "sprint" if (distance_m or 0) <= 400 else "endurance"
    if group in ("steeple", "walk"):
        return "endurance"
    return {"jump_h": "jumps", "jump_v": "vertical", "throw": "throws", "combined": "combined"}.get(group, group)


def change(prev: float, new: float, lower: bool) -> float:
    """Изменение в процентах, плюс — лучше."""
    return (prev - new) / prev * 100 if lower else (new - prev) / prev * 100


def apply(value: float, pct: float, lower: bool) -> float:
    """Результат, изменённый на pct процентов (плюс — лучше)."""
    return value * (1 - pct / 100) if lower else value * (1 + pct / 100)


def age_band(age: int) -> str:
    if age <= 13:
        return "≤13"
    if age <= 22:
        return str(age)
    for top, label in ((25, "23–25"), (29, "26–29"), (34, "30–34")):
        if age <= top:
            return label
    return "35+"


def gap_band(gap: float) -> str:
    """Насколько СБ хуже ЛР (в процентах): «на ЛР», до 2%, до 5%, больше."""
    if gap <= 0.05:
        return "pb"
    return "≤2" if gap <= 2 else "≤5" if gap <= 5 else ">5"


def trend_band(trend: float | None) -> str:
    """Динамика прошлого года: рос, стоял, падал или первый сезон."""
    if trend is None:
        return "new"
    return "up" if trend > 1 else "down" if trend < -1 else "flat"


def level_band(rank: int) -> str:
    """Уровень спортсмена по месту в стране в сезоне: у сильнейших результат меняется намного меньше."""
    if not rank:
        return "rest"
    return "top8" if rank <= 8 else "top24" if rank <= 24 else "rest"


def starts_band(starts: int) -> str:
    """Сколько стартов в сезоне: лучший из одного старта — случайнее, чем из пяти."""
    return "1" if starts <= 1 else "2–4" if starts <= 4 else "5+"


def keys(fam: str, sex: str, age: int, gap: float, trend: float | None, rank: int = 0, starts: int = 2) -> list[tuple]:
    """Ключи групп похожих случаев от самой узкой к общей. Уровень спортсмена держим до последнего."""
    a, g, t, lv, st = age_band(age), gap_band(gap), trend_band(trend), level_band(rank), starts_band(starts)
    return [(fam, sex, a, g, t, lv, st), (fam, a, g, t, lv), (fam, a, g, lv), (fam, a, lv), (fam, lv), (fam,)]


def quantile(ordered: list[float], q: float) -> float:
    """Квантиль отсортированного списка с линейной интерполяцией."""
    if len(ordered) == 1:
        return ordered[0]
    pos = q * (len(ordered) - 1)
    lo = math.floor(pos)
    hi = min(lo + 1, len(ordered) - 1)
    return ordered[lo] + (ordered[hi] - ordered[lo]) * (pos - lo)


class Cells:
    """Изменения СБ за год, разложенные по группам похожих случаев."""

    def __init__(self, min_cell: int = MIN_CELL):
        self.min_cell = min_cell
        self.data: dict[tuple, list[float]] = defaultdict(list)
        self._sorted = False

    def add(self, ks: list[tuple], pct: float) -> None:
        if abs(pct) > MAX_CHANGE:
            return
        for k in ks:
            self.data[k].append(pct)
        self._sorted = False

    def lookup(self, ks: list[tuple]) -> tuple[list[float], int]:
        """Изменения самой узкой группы, где случаев достаточно: (отсортированный список, уровень 0 — самая узкая)."""
        if not self._sorted:
            for v in self.data.values():
                v.sort()
            self._sorted = True
        for level, k in enumerate(ks):
            v = self.data.get(k)
            if v and len(v) >= self.min_cell:
                return v, level
        last = self.data.get(ks[-1]) or []
        return last, len(ks) - 1


@dataclass
class Prediction:
    expected: float
    lo: float          # худшая граница широкого диапазона (80%)
    hi: float          # лучшая граница широкого диапазона
    lo50: float        # вероятный диапазон (50%)
    hi50: float
    median_pct: float
    n: int             # похожих случаев
    level: int         # 0 — самая узкая группа


def predict(base: float, lower: bool, changes: list[float], level: int = 0) -> Prediction | None:
    if not changes:
        return None
    med = quantile(changes, 0.5)
    worse, best = quantile(changes, Q_LO), quantile(changes, Q_HI)
    return Prediction(apply(base, med, lower), apply(base, worse, lower), apply(base, best, lower),
                      apply(base, quantile(changes, Q50_LO), lower), apply(base, quantile(changes, Q50_HI), lower),
                      med, len(changes), level)


def probability(base: float, lower: bool, changes: list[float], mark: float) -> float | None:
    """Доля похожих случаев, в которых результат стал бы не хуже mark."""
    if not changes or not base:
        return None
    need = change(base, mark, lower)          # на сколько процентов надо улучшиться
    ok = len(changes) - _bisect_left(changes, need)
    return ok / len(changes)


def _bisect_left(a: list[float], x: float) -> int:
    import bisect

    return bisect.bisect_left(a, x - 1e-6)      # 9.8 против 10.0 — ровно 2%, а не 2.0000000000000018


# --- Ряды результатов ------------------------------------------------------------------------------------------------

@dataclass
class Point:
    """Лучший результат сезона в одном ряду (спортсмен, вид, снаряд)."""
    value: float
    result: str
    starts: int
    rank: int = 0      # место в стране в сезоне (вид, снаряд, пол); 0 — неизвестно


def series_features(points: dict[int, Point], year: int, lower: bool) -> tuple | None:
    """Для прогноза на year+1 по сезону year: (отставание СБ от ЛР до year включительно в %, динамика к year−1,
    место в стране, стартов)."""
    sb = points.get(year)
    if sb is None:
        return None
    pb = min(p.value for y, p in points.items() if y <= year) if lower else \
        max(p.value for y, p in points.items() if y <= year)
    gap = -change(pb, sb.value, lower)          # плюс — СБ хуже ЛР
    prev = points.get(year - 1)
    trend = change(prev.value, sb.value, lower) if prev else None
    return gap, trend, sb.rank, sb.starts


def build_cells(series: dict, meta: dict, until: int, min_cell: int = MIN_CELL) -> Cells:
    """Обучение: все пары «СБ сезона → СБ следующего сезона», где следующий сезон раньше until."""
    cells = Cells(min_cell)
    for (a, d, _impl), points in series.items():
        info = meta.get((a, d))
        if not info:
            continue
        fam, sex, birth_year, lower = info
        for y in points:
            nxt = points.get(y + 1)
            if nxt is None or y + 1 >= until or y < FIRST_FULL_SEASON:
                continue
            cells.add(keys(fam, sex, y + 1 - birth_year, *series_features(points, y, lower)),
                      change(points[y].value, nxt.value, lower))
    return cells


def forecast_one(points: dict[int, Point], info: tuple, cells: Cells, target: int) -> Prediction | None:
    """Прогноз СБ на сезон target по сезону target−1."""
    fam, sex, birth_year, lower = info
    feats = series_features(points, target - 1, lower)
    if feats is None:
        return None
    changes, level = cells.lookup(keys(fam, sex, target - birth_year, *feats))
    return predict(points[target - 1].value, lower, changes, level)


def backtest(series: dict, meta: dict, years: list[int], focus: dict | None = None, min_cell: int = MIN_CELL) -> dict:
    """Проверка на прошлых сезонах: для каждого года модель учится только на годах до него.
    Ошибка в процентах от результата: модель против «результат = СБ прошлого сезона»; доля попаданий в диапазон.
    focus — {год: множество спортсменов} (составы сборной): отдельная строка «только сборная»."""
    acc = defaultdict(lambda: {"n": 0, "model": 0.0, "sb": 0.0, "closer": 0, "inside": 0, "inside50": 0})
    for target in years:
        cells = build_cells(series, meta, target, min_cell)
        team = (focus or {}).get(target, set())
        for (a, d, _impl), points in series.items():
            fact = points.get(target)
            info = meta.get((a, d))
            if fact is None or not info or target - 1 not in points:
                continue
            pred = forecast_one(points, info, cells, target)
            if pred is None:
                continue
            lower = info[3]
            err_model = abs(change(fact.value, pred.expected, lower))
            err_sb = abs(change(fact.value, points[target - 1].value, lower))
            lo, hi = sorted((pred.lo, pred.hi))
            lo50, hi50 = sorted((pred.lo50, pred.hi50))
            for k in ((d, info[1]), ("all",)) + ((("team",),) if a in team else ()):
                s = acc[k]
                s["n"] += 1
                s["model"] += err_model
                s["sb"] += err_sb
                s["closer"] += err_model < err_sb
                s["inside"] += lo - 1e-9 <= fact.value <= hi + 1e-9
                s["inside50"] += lo50 - 1e-9 <= fact.value <= hi50 + 1e-9
    out = {}
    for k, s in acc.items():
        n = s["n"]
        out[k] = {"n": n, "model": round(s["model"] / n, 2), "sb": round(s["sb"] / n, 2),
                  "gain": round((1 - s["model"] / s["sb"]) * 100) if s["sb"] else 0,
                  "closer": round(s["closer"] / n * 100), "inside": round(s["inside"] / n * 100),
                  "inside50": round(s["inside50"] / n * 100)}
    return out


# --- Данные из базы --------------------------------------------------------------------------------------------------

def load_series() -> tuple[dict, dict, dict]:
    """Все результаты базы: ряды {(спортсмен, вид, снаряд): {сезон: Point}}, {(спортсмен, вид): (группа видов, пол,
    год рождения, меньше-лучше)} и {вид: Discipline}."""
    from apps.athletes.models import Athlete, ProtocolResult, is_hand_timed
    from apps.competitions.models import Discipline

    disciplines = {d.pk: d for d in Discipline.objects.exclude(group="relay")}
    people = {a: (sex, birth.year) for a, sex, birth in
              Athlete.objects.exclude(status=Athlete.Status.GUEST).values_list("pk", "sex", "birth_date")}
    hand = {}
    series: dict = defaultdict(dict)
    qs = (ProtocolResult.objects.exclude(value=None).exclude(wind__gt=2).filter(discipline_id__in=list(disciplines))
          .values_list("athlete_id", "discipline_id", "implement", "date", "value", "result"))
    for a, d_id, impl, day, value, result in qs.iterator(chunk_size=20000):
        if a not in people or not value:
            continue
        d = disciplines[d_id]
        h = hand.get((d_id, result))
        if h is None:
            h = hand[(d_id, result)] = is_hand_timed(d, result)
        if h:
            continue
        v = float(value)
        pts = series[(a, d_id, impl)]
        cur = pts.get(day.year)
        if cur is None:
            pts[day.year] = Point(v, result, 1)
        else:
            cur.starts += 1
            if (v < cur.value) if d.lower_is_better else (v > cur.value):
                cur.value, cur.result = v, result
    # место в стране в каждом сезоне: вид, снаряд, пол
    tables = defaultdict(list)
    for (a, d_id, impl), pts in series.items():
        for y, pt in pts.items():
            tables[(d_id, impl, people[a][0], y)].append(pt)
    for (d_id, *_), pts in tables.items():
        pts.sort(key=lambda pt: pt.value, reverse=not disciplines[d_id].lower_is_better)
        for i, pt in enumerate(pts, 1):
            pt.rank = i
    meta = {}
    for a, d_id, _ in series:
        d = disciplines[d_id]
        sex, birth = people[a]
        meta[(a, d_id)] = (family(d.group, d.distance_m), sex, birth, d.lower_is_better)
    return dict(series), meta, disciplines


def eligible(group: str, natural: str) -> bool:
    """Может ли спортсмен своей возрастной группы выступать в группе норматива (по правилам WA/EA)."""
    if group == "SEN":
        return natural not in ("U14", "U16")
    if group == "U20":
        return natural in ("U18", "U20")
    return group == natural


def default_target() -> int:
    """Сезон прогноза: с октября — следующий год (летний сезон закончился), до октября — текущий."""
    from django.utils import timezone

    today = timezone.localdate()
    return today.year + 1 if today.month >= 10 else today.year


def standards_stamp(target: int) -> tuple:
    """Отпечаток нормативов сезона: поменяли норматив в админке — прогноз пересчитается, точность модели — нет."""
    from .models import QualifyingStandard

    return tuple(QualifyingStandard.objects.filter(season=target).order_by("pk")
                 .values_list("pk", "name", "discipline_id", "sex", "group", "value", "final_value"))


def forecast(target: int) -> dict:
    data = dict(_forecast(target, standards_stamp(target)))
    data.update(_accuracy(target))
    return data


@cached("forecast_acc")
def _accuracy(target: int) -> dict:
    """Точность на последних 8 сезонах до target (долго: модель учится заново на каждый сезон)."""
    from .progress import squads

    series, meta, disciplines = load_series()
    team = squads()
    years = [y for y in range(FIRST_FULL_SEASON + 4, target) if any(y in p for p in series.values())][-8:]
    focus = {y: {a for a, ys in team.items() if y in ys} for y in years}
    acc = backtest(series, meta, years, focus)
    by_disc = sorted(([disciplines[k[0]], k[1], v] for k, v in acc.items() if len(k) == 2 and v["n"] >= 30),
                     key=lambda x: (x[0].sort_order, x[0].name, x[1]))
    return {"years": years, "accuracy": {"all": acc.get(("all",)), "team": acc.get(("team",)),
                                         "disciplines": [{"discipline": d.name, "d": d.pk, "sex": sex, **v}
                                                         for d, sex, v in by_disc]}}


@cached("forecast")
def _forecast(target: int, stamp: tuple) -> dict:
    """Прогноз на сезон target для кандидатов (составы сборной target и target−1 и все, кто близок к нормативу),
    вероятности нормативов и финалов."""
    from apps.athletes.models import Athlete

    from .models import QualifyingStandard
    from .progress import fmt, squads
    from .services import group_of

    series, meta, disciplines = load_series()
    team = squads()
    cells = build_cells(series, meta, target)
    standards = defaultdict(list)
    for st in QualifyingStandard.objects.filter(season=target).exclude(value=None).order_by("name"):
        standards[(st.discipline_id, st.sex)].append(st)
    squad_ids = {a for a, ys in team.items() if target in ys or target - 1 in ys}
    from .champs import trends

    champs = trends(target)
    codes = {d.pk: d.code for d in disciplines.values()}

    rows = []
    for (a, d_id, impl), points in series.items():
        if target - 1 not in points:
            continue
        info = meta[(a, d_id)]
        fam, sex, birth_year, lower = info
        feats = series_features(points, target - 1, lower)
        changes, level = cells.lookup(keys(fam, sex, target - birth_year, *feats))
        base = points[target - 1].value
        pred = predict(base, lower, changes, level)
        if pred is None:
            continue
        natural = group_of(date(birth_year, 7, 1), target)       # группа зависит только от года рождения
        checks, near = [], False
        for st in standards.get((d_id, sex), []):
            if not eligible(st.group, natural) or (impl and st.group in ("SEN", "U23")):
                continue                     # не та группа или результат с юношеским снарядом/барьерами
            mark = float(st.value)
            final = float(st.final_value) if st.final_value is not None else None
            near = near or change(mark, pred.expected, lower) >= -NEAR_STANDARD
            checks.append({"name": st.name, "group": st.group, "mark": st.result,
                           "p": probability(base, lower, changes, mark), "final": st.final_result,
                           "p_final": probability(base, lower, changes, final) if final else None})
        finals = []
        if not impl and eligible("SEN", natural):
            for champ in ("WCH", "ECH"):
                t = champs.get((champ, codes[d_id], sex))
                if t and t["eighth"]:
                    eighth, third = t["eighth"]["value"], (t["third"] or {}).get("value")
                    finals.append({"name": f"{'ЧМ' if champ == 'WCH' else 'ЧЕ'} {t['year']}",
                                   "mark": eighth, "p": probability(base, lower, changes, eighth),
                                   "p_medal": probability(base, lower, changes, third) if third else None})
                    near = near or change(eighth, pred.expected, lower) >= -NEAR_STANDARD
        if a not in squad_ids and not near:
            continue
        d = disciplines[d_id]
        pb_year, pb = min(points.items(), key=lambda kv: kv[1].value if lower else -kv[1].value)
        rows.append({"athlete": a, "discipline": d_id, "implement": impl, "sex": sex, "birth": birth_year,
                     "group": natural, "sb": points[target - 1].result, "sb_starts": points[target - 1].starts,
                     "pb": pb.result, "pb_year": pb_year, "expected": fmt(pred.expected, d.unit),
                     "expected_value": pred.expected, "lo": fmt(pred.lo, d.unit), "hi": fmt(pred.hi, d.unit),
                     "lo50": fmt(pred.lo50, d.unit), "hi50": fmt(pred.hi50, d.unit), "rank": points[target - 1].rank,
                     "pct": round(pred.median_pct, 1), "n": pred.n, "level": pred.level, "checks": checks,
                     "best_p": max((c["p"] for c in checks if c["p"] is not None), default=None),
                     "finals": [dict(f, mark=fmt(f["mark"], d.unit)) for f in finals]})

    people = {x.pk: x for x in Athlete.objects.filter(pk__in={r["athlete"] for r in rows}).select_related("region")}
    for r in rows:
        x = people[r["athlete"]]
        ys = team.get(x.pk, {})
        r.update(name=x.full_name, region=x.region.name if x.region else "",
                 squad=ys.get(target) or ys.get(target - 1, ""))
    order = {d.pk: (d.sort_order, d.name) for d in disciplines.values()}
    rows.sort(key=lambda r: (order[r["discipline"]], r["sex"], r["implement"],
                             r["expected_value"] if meta[(r["athlete"], r["discipline"])][3] else -r["expected_value"]))
    return {"target": target, "rows": rows, "standards": len(stamp)}
