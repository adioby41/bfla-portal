"""«Дорога к ОИ 2028»: кому сколько до норматива LA28 и какие шансы на отбор (Дима, 09.12.2026).

Система отбора World Athletics на Игры в Лос-Анджелесе (версия 09.11.2026): около 40% мест по нормативам,
остальные по мировому рейтингу, не больше трёх спортсменов от страны в виде. Окно отбора индивидуальных видов
19.06.2027 – 18.06.2028 (10 000 м, многоборья, ходьба, эстафеты с 19.12.2026, марафон с 01.11.2026).
Источник: https://stillmed.olympics.com/media/Documents/Olympic-Games/LA28/ATH-LA28-Qualification-System.pdf

Методы:
1. Лучший результат за окно отбора. Как в «Прогнозе», но шаг до Игр: у всех похожих спортсменов в истории базы
   (группа видов, пол, возраст, отрыв СБ от ЛР, динамика, место в стране, число стартов) берётся, насколько
   лучший результат следующих сезонов до года Игр отличался от СБ базового сезона.
2. Розыгрыш отбора (Монте-Карло). Каждому кандидату вида тысячи раз выпадает результат окна из его распределения;
   прошёл тот, кто выполнил норматив или попал в «зону рейтинга», и не больше трёх от страны (сначала
   нормативщики). Вероятность отбора — доля розыгрышей, где спортсмен в тройке; ожидаемое число олимпийцев —
   сумма вероятностей.
3. Нужный темп: сколько процентов в год надо прибавлять до норматива и сколько обычно прибавляют похожие.
4. Финал Игр: ожидаемый результат 8-го места ЧМ (тенденция финалов, champs.py) как планка финала.
5. Проверка вероятностей на прошлых сезонах (калибровка): предсказанная вероятность против того, как было.

«Зона рейтинга» — оценка: насколько хуже норматива обычно проходили последние по рейтингу в Париже-2024.
Настоящая граница зависит от числа нормативщиков и очков за место на международных стартах.

Оговорка о допуске: World Athletics с 2022 года не допускает спортсменов Беларуси (подтверждено 02.12.2026);
пока это так, внутренние старты не дают ни норматива, ни рейтинговых очков. Расчёт показывает спортивный уровень."""

from __future__ import annotations

import random
from collections import defaultdict
from . import forecast as F
from .services import FIRST_FULL_SEASON, cached

GAMES = 2028
GAMES_NAME = "ОИ 2028, Лос-Анджелес"
SOURCE = "https://stillmed.olympics.com/media/Documents/Olympic-Games/LA28/ATH-LA28-Qualification-System.pdf"
WINDOW = "19.06.2027 – 18.06.2028"

# код вида → (норматив М, норматив Ж, мест в виде у каждого пола); время в секундах
EVENTS = {
    "run-100": (9.93, 10.96, 50), "run-200": (19.95, 22.25, 40), "run-400": (44.40, 49.90, 48),
    "run-800": (103.00, 117.00, 48), "run-1500": (210.00, 237.50, 45), "run-5000": (770.00, 874.00, 42),
    "run-10000": (1608.00, 1830.00, 27), "hurdles-110": (13.18, None, 40), "hurdles-100": (None, 12.58, 40),
    "hurdles-400": (48.00, 54.00, 40), "steeple-3000": (487.50, 546.00, 30), "high-jump": (2.32, 1.97, 32),
    "pole-vault": (5.90, 4.80, 32), "long-jump": (8.30, 6.90, 32), "triple-jump": (17.35, 14.50, 32),
    "shot-put": (21.50, 19.30, 32), "discus": (67.20, 65.00, 32), "hammer": (78.50, 74.00, 32),
    "javelin": (85.50, 63.80, 32), "combined-10": (8650, None, 24), "combined-7": (None, 6550, 24),
    "marathon": (7500.0, 8540.0, 70),
}
# Насколько хуже норматива проходили по рейтингу (Париж-2024, оценка), %
ZONE = {"sprint": 1.5, "endurance": 2.0, "jumps": 4.0, "vertical": 4.0, "throws": 4.5, "combined": 4.0}
PER_COUNTRY = 3
SIMS = 4000
TOP = 8                 # в каждом виде показываем 8 лучших
NEAR = 10.0             # и всех, кто хуже норматива не больше чем на 10%


# --- Чистые функции --------------------------------------------------------------------------------------------------

def zone_mark(std: float, fam: str, lower: bool) -> float:
    return F.apply(std, -ZONE.get(fam, 3.0), lower)


def gap_pct(value: float, mark: float, lower: bool) -> float:
    """На сколько процентов результат хуже отметки (плюс — хуже, минус — уже лучше)."""
    return -F.change(mark, value, lower)


def need_per_year(value: float, mark: float, lower: bool, years: float) -> float:
    """Сколько процентов в год прибавлять, чтобы дойти до отметки за years лет (0 — уже есть)."""
    need = F.change(value, mark, lower)
    return round(max(need, 0.0) / years, 2) if years > 0 else 0.0


def status(p_std: float | None, p_sel: float | None, gap: float | None) -> tuple[str, str]:
    """Короткий вывод для строки: (код, подпись)."""
    if gap is not None and gap <= 0:
        return "std", "уровень норматива"
    if p_sel is None:
        return "none", "нет расчёта"
    if p_sel >= 0.5:
        return "high", "реальный шанс"
    if p_sel >= 0.2:
        return "mid", "борьба за место"
    if p_sel >= 0.05:
        return "low", "нужен рывок"
    return "far", "далеко"


def simulate(cands: list[dict], std: float | None, zone: float | None, lower: bool,
             sims: int = SIMS, seed: int = 28) -> dict:
    """Розыгрыш отбора внутри вида. cands: {"id", "base", "changes" (отсортированные % изменения)}.
    Возвращает {id: {"p_std", "p_zone", "p_sel"}} и распределение числа прошедших."""
    rnd = random.Random(seed)
    hits = {c["id"]: [0, 0, 0] for c in cands}
    count = defaultdict(int)
    usable = [c for c in cands if c["changes"]]
    for _ in range(sims):
        std_ok, zone_ok = [], []
        for c in usable:
            v = F.apply(c["base"], rnd.choice(c["changes"]), lower)
            key = v if lower else -v
            if std is not None and ((v <= std) if lower else (v >= std)):
                std_ok.append((key, c["id"]))
                hits[c["id"]][0] += 1
                hits[c["id"]][1] += 1
            elif zone is not None and ((v <= zone) if lower else (v >= zone)):
                zone_ok.append((key, c["id"]))
                hits[c["id"]][1] += 1
        chosen = [i for _, i in sorted(std_ok)][:PER_COUNTRY]
        chosen += [i for _, i in sorted(zone_ok)][:PER_COUNTRY - len(chosen)]
        for i in chosen:
            hits[i][2] += 1
        count[len(chosen)] += 1
    out = {}
    for c in cands:
        h = hits[c["id"]]
        out[c["id"]] = ({"p_std": h[0] / sims, "p_zone": h[1] / sims, "p_sel": h[2] / sims} if c["changes"]
                        else {"p_std": None, "p_zone": None, "p_sel": None})
    return {"athletes": out, "count": {k: v / sims for k, v in sorted(count.items())}}


def build_window_cells(series: dict, meta: dict, horizon: int, until: int) -> F.Cells:
    """Изменение от СБ сезона y к лучшему результату сезонов y+1..y+horizon (хотя бы один из них есть).
    until — первый сезон, который учить нельзя (для честной проверки на прошлом)."""
    cells = F.Cells(F.MIN_CELL)
    for (a, d, _i), pts in series.items():
        info = meta.get((a, d))
        if not info:
            continue
        fam, sex, by, lower = info
        for y in pts:
            if y < FIRST_FULL_SEASON or y + horizon >= until:
                continue
            nxt = [pts[y + k].value for k in range(1, horizon + 1) if y + k in pts]
            if not nxt:
                continue
            best = min(nxt) if lower else max(nxt)
            ch = F.change(pts[y].value, best, lower)
            if abs(ch) > F.MAX_CHANGE * horizon:
                continue
            for k in F.keys(fam, sex, y + horizon - by, *F.series_features(pts, y, lower)):
                cells.data[k].append(ch)
            cells._sorted = False
    return cells


def calibration(series: dict, meta: dict, horizon: int, bases: list[int], step: float = 2.0) -> dict:
    """Проверка вероятностей: для каждого прошлого сезона модель учится только на годах до него и называет
    вероятность прибавить step% за окно; сравниваем с тем, как было. Корзины по 20%, плюс оценка Брайера."""
    buckets = defaultdict(lambda: [0, 0, 0.0])
    brier, n = 0.0, 0
    for base in bases:
        cells = build_window_cells(series, meta, horizon, base + 1)
        for (a, d, _i), pts in series.items():
            info = meta.get((a, d))
            if not info or base not in pts or pts[base].rank > 24 or not pts[base].rank:
                continue
            nxt = [pts[base + k].value for k in range(1, horizon + 1) if base + k in pts]
            if not nxt:
                continue
            fam, sex, by, lower = info
            changes, _ = cells.lookup(F.keys(fam, sex, base + horizon - by, *F.series_features(pts, base, lower)))
            if not changes:
                continue
            mark = F.apply(pts[base].value, step, lower)
            p = F.probability(pts[base].value, lower, changes, mark)
            best = min(nxt) if lower else max(nxt)
            fact = (best <= mark + 1e-9) if lower else (best >= mark - 1e-9)
            b = min(int(p * 5), 4)
            buckets[b][0] += 1
            buckets[b][1] += fact
            buckets[b][2] += p
            brier += (p - fact) ** 2
            n += 1
    rows = [{"label": f"{b * 20}–{b * 20 + 20}%", "n": v[0], "said": round(v[2] / v[0] * 100),
             "was": round(v[1] / v[0] * 100)} for b, v in sorted(buckets.items()) if v[0]]
    base_rate = sum(v[1] for v in buckets.values()) / n if n else 0
    return {"rows": rows, "n": n, "brier": round(brier / n, 3) if n else None,
            "brier_naive": round(base_rate * (1 - base_rate), 3) if n else None, "step": step, "bases": bases}


# --- Данные из базы --------------------------------------------------------------------------------------------------

def base_season() -> int:
    """Последний законченный летний сезон: с октября — текущий год, до октября — прошлый."""
    return F.default_target() - 1


def olympics() -> dict:
    return _olympics(base_season())


@cached("olympics")
def _olympics(base: int) -> dict:
    from apps.athletes.models import Athlete

    from .champs import trends
    from .progress import fmt, squads

    horizon = max(GAMES - base, 1)
    series, meta, disciplines = F.load_series()
    by_code = {d.code: d for d in disciplines.values()}
    cells = build_window_cells(series, meta, horizon, base + 1)
    yearly = F.build_cells(series, meta, base + 1)
    team = squads()
    finals = trends(GAMES - 1)

    groups = defaultdict(list)
    for (a, d_id, impl), pts in series.items():
        d = disciplines[d_id]
        if d.code not in EVENTS or impl:
            continue
        recent = [y for y in (base - 1, base) if y in pts]
        if recent:
            groups[(d.code, meta[(a, d_id)][1])].append((a, d, pts, recent))

    events, rows = [], []
    order = list(EVENTS)
    for (code, sex), lst in sorted(groups.items(), key=lambda kv: (order.index(kv[0][0]), kv[0][1] != "M")):
        d = lst[0][1]
        lower = d.lower_is_better
        m, w, quota = EVENTS[code]
        std = m if sex == "M" else w
        if std is None:
            continue
        fam = F.family(d.group, d.distance_m)
        zone = zone_mark(std, fam, lower)
        final8 = (finals.get(("WCH", code, sex)) or {}).get("eighth")
        final8 = final8["value"] if final8 else None

        def best_recent(item):
            vals = [item[2][y].value for y in item[3]]
            return min(vals) if lower else max(vals)
        lst.sort(key=lambda it: best_recent(it) if lower else -best_recent(it))
        picked = []
        for i, it in enumerate(lst):
            b = best_recent(it)
            if i < TOP or gap_pct(b, std, lower) <= NEAR:
                picked.append(it)
        cands, info = [], {}
        for a, _d, pts, recent in picked:
            fam_, sx, by, _ = meta[(a, d.pk)]
            row = {"athlete": a, "code": code, "discipline": d.pk, "sex": sex, "birth": by, "age": GAMES - by,
                   "unit": d.unit}
            pb_year, pb = min(pts.items(), key=lambda kv: kv[1].value if lower else -kv[1].value)
            best = best_recent((a, d, pts, recent))
            row.update(pb=pb.result, pb_year=pb_year, sb=pts[base].result if base in pts else "",
                       sb_prev=pts[base - 1].result if base - 1 in pts else "",
                       starts=pts[base].starts if base in pts else 0, rank=pts[base].rank if base in pts else 0,
                       best=fmt(best, d.unit), gap=round(gap_pct(best, std, lower), 2),
                       gap_abs=fmt(abs(best - std), d.unit) if d.unit != "points" else f"{abs(best - std):.0f}",
                       zone_gap=round(gap_pct(best, zone, lower), 2))
            changes = []
            if base in pts:
                feats = F.series_features(pts, base, lower)
                changes, level = cells.lookup(F.keys(fam_, sx, GAMES - by, *feats))
                pred = F.predict(pts[base].value, lower, changes, level)
                typical, _ = yearly.lookup(F.keys(fam_, sx, base + 1 - by, *feats))
                if pred:
                    row.update(expected=fmt(pred.expected, d.unit), lo50=fmt(pred.lo50, d.unit),
                               hi50=fmt(pred.hi50, d.unit), lo=fmt(pred.lo, d.unit), hi=fmt(pred.hi, d.unit),
                               n=pred.n, level=pred.level)
                    row["p_final"] = F.probability(pts[base].value, lower, changes, final8) if final8 else None
                row["need_year"] = need_per_year(pts[base].value, std, lower, horizon)
                row["typical_year"] = round(F.quantile(typical, 0.5), 2) if typical else None
                row["best_year"] = round(F.quantile(typical, 0.9), 2) if typical else None
            cands.append({"id": a, "base": pts[base].value if base in pts else 0, "changes": changes})
            info[a] = row
        sim = simulate(cands, std, zone, lower)
        for a, p in sim["athletes"].items():
            info[a].update(p)
            info[a]["status"], info[a]["status_label"] = status(p["p_std"], p["p_sel"], info[a]["gap"])
        ranked = sorted(info.values(), key=lambda r: (-(r.get("p_sel") or 0), r["gap"]))
        rows += ranked
        expected = sum(r.get("p_sel") or 0 for r in ranked)
        events.append({"code": code, "sex": sex, "discipline": d.pk, "name": d.name, "std": fmt(std, d.unit),
                       "zone": fmt(zone, d.unit), "quota": quota, "final8": fmt(final8, d.unit) if final8 else "",
                       "leader": ranked[0]["athlete"] if ranked else None, "best_gap": min(r["gap"] for r in ranked),
                       "expected": round(expected, 2), "p_any": round(1 - sim["count"].get(0, 1.0), 3),
                       "count": sim["count"], "n": len(ranked)})

    people = {x.pk: x for x in Athlete.objects.filter(pk__in={r["athlete"] for r in rows}).select_related("region")}
    for r in rows:
        x = people[r["athlete"]]
        ys = team.get(x.pk, {})
        r.update(name=x.full_name, region=x.region.name if x.region else "", squad=ys.get(base + 1) or ys.get(base, ""))
    names = {r["athlete"]: r["name"] for r in rows}
    for e in events:
        e["leader_name"] = names.get(e["leader"], "")
    bases = [y for y in range(FIRST_FULL_SEASON + 3, base - horizon + 1)][-6:]
    return {"base": base, "horizon": horizon, "rows": rows, "events": events,
            "expected": round(sum(e["expected"] for e in events), 1),
            "calibration": calibration(series, meta, horizon, bases)}
