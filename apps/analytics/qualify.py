"""Отбор на ЧМ-2027 (Пекин) и ОИ-2028 (Лос-Анджелес): «теневой рейтинг» и «дефицит календаря» (ТЗ Димы 09.12.2026).

Два контура отбора World Athletics, как в положениях об отборе:
  A. Норматив: хотя бы один результат не хуже норматива в окне отбора на старте категории C и выше
     (чемпионат РБ на стадионе — категория B, засчитывается; прочие внутренние старты — нет).
  B. Рейтинг: средние очки K лучших выступлений (очки за результат по таблицам WA + очки за место в финале
     по категории старта) не ниже порога — очков спортсмена на последнем месте квоты в мировом рейтинге
     (не больше трёх от страны, без России и Беларуси). Порог неизвестен заранее, поэтому разыгрывается
     вокруг нынешнего значения: N(μ, σ).
  P(отбор) = P(норматив ∪ рейтинг), затем не больше трёх от страны в виде (сначала нормативщики).

Модель спортсмена (в очках WA за результат, по всем стартам за 2 года):
  * форма μ — среднее с весами по давности (EWMA, полураспад 180 дней); «пик» μ_peak — то же по верхней половине;
  * разброс σ — по стартам двух сезонов, при малом числе стартов подтягивается к типичному для группы видов
    (байесовское сжатие, k = 5);
  * прогресс к окну отбора — изменение СБ у похожих спортсменов в истории базы (возраст, отрыв от ЛР, динамика,
    уровень; для молодых это и есть возрастная кривая), для ОИ — два года;
  * календарь — сколько стартов какой категории у спортсмена за последний год; место на внутренних стартах — как
    бывало у него, на международных — по силе поля относительно порога.
Режим «дефицит календаря»: те же старты, но все внутренние старты категории F заменены международными C —
насколько вырос бы шанс, будь у спортсмена доступ к стартам с рейтинговыми очками.

Оговорка: World Athletics с 2022 года не допускает спортсменов Беларуси (подтверждено 02.12.2026), поэтому всё это —
«теневой» расчёт: каким был бы отбор при допуске. Пороги — по мировому рейтингу на начало декабря 2026
(apps/analytics/data/wa_rankings.txt), ходьба не считается (на ЧМ/ОИ теперь полумарафон и марафон ходьбы,
в базе 20 и 35 км)."""

from __future__ import annotations

import math
import zlib
from collections import defaultdict
from datetime import date, timedelta
from pathlib import Path

import numpy as np

from . import forecast as F
from .services import cached

DATA = Path(__file__).resolve().parent / "data"
SIMS = 10000
HALF_LIFE = 180.0          # дней: вес старта полугодовой давности — половина
SHRINK_K = 5               # байесовское сжатие σ: столько «типичных» стартов добавляется к своим
PER_COUNTRY = 3
EXCLUDED = {"RUS", "BLR"}  # не допущены — в пороге их места не занимают
NEAR = 12.0                # кандидаты: 8 лучших в виде и все, кто хуже норматива не больше чем на 12%
TOP = 8
CATS = ["OW", "DF", "GW", "GL", "A", "B", "C", "D", "E", "F"]
STD_CATS = {"OW", "DF", "GW", "GL", "A", "B", "C"}   # норматив засчитывается только здесь
OWN = {"B", "D", "E", "F"}                           # внутренние старты: место — как бывало у спортсмена
ZONES = [("green", "Зелёная зона", 0.75), ("bubble", "На грани", 0.30), ("reserve", "Резерв прорыва", 0.10),
         ("out", "Вне зоны", 0.0)]
K_EVENT = {"run-5000": 3, "steeple-3000": 3, "run-10000": 2, "combined-10": 2, "combined-7": 2, "marathon": 2}
SIGMA0 = {"sprint": 22.0, "endurance": 28.0, "jumps": 32.0, "vertical": 35.0, "throws": 30.0, "combined": 40.0}

# Очки за место в финале по категориям (World Ranking Rules 2026): места 1–12
_PLACING_ROWS = {
    "A": """260 170 140 120 100 70 42 28 18 11|230 150 120 105 84 56 35 24 15 7|210 130 110 95 77 49 31 21 13 4|
190 120 100 85 70 42 28 18 11 0|175 110 90 75 63 38 25 15 9 0|160 100 80 70 56 34 22 13 7 0|150 95 75 65 49 30 19 12 0 0|
140 90 70 60 42 27 16 11 0 0|91 63 49 42 35 24 14 0 0 0|84 56 42 35 31 21 12 0 0 0|77 49 35 31 27 18 10 0 0 0|
70 42 32 28 24 15 8 0 0 0""",
    "D": """215 130 115 95 70 50 35 25 14 8|190 115 95 85 63 42 28 19 11 5|170 100 85 77 56 35 24 15 9 3|
155 87 77 70 49 31 21 13 8 0|140 80 70 63 42 27 18 11 7 0|130 73 63 56 35 24 16 9 6 0|120 66 56 49 31 21 14 8 0 0|
110 59 49 42 27 18 13 7 0 0|77 49 39 32 24 15 11 0 0 0|70 42 32 28 21 13 9 0 0 0|63 38 28 24 18 11 8 0 0 0|
56 35 25 21 15 9 7 0 0 0""",
    "H": """200 125 100 80 56 42 32 21 14 7|175 105 85 65 49 35 27 15 10 4|160 95 75 55 42 31 22 13 7 2|
145 85 65 46 35 27 18 11 6 0|130 75 56 39 31 24 15 10 5 0|120 67 49 35 27 21 13 9 4 0|110 60 42 31 24 18 12 8 0 0|
100 53 35 28 21 15 11 7 0 0|67 35 28 21 18 13 10 0 0 0|60 28 22 18 15 11 9 0 0 0|53 24 19 15 13 9 8 0 0 0|
46 21 17 14 11 8 7 0 0 0""",
}


def _placing(table: str) -> dict[str, list[int]]:
    rows = [[int(x) for x in r.split()] for r in _PLACING_ROWS[table].replace("\n", "").split("|")]
    return {c: [rows[p][i] for p in range(12)] for i, c in enumerate(CATS)}


PLACING = {t: _placing(t) for t in _PLACING_ROWS}


def placing_table(code: str) -> str:
    """A — общая, D — 5000 м и с/п, H — 10 000 м и многоборья (марафон — близко к H, оценка)."""
    if code in ("run-5000", "steeple-3000"):
        return "D"
    return "H" if code in ("run-10000", "combined-10", "combined-7", "marathon") else "A"


# Сила поля на международных стартах, относительно порога отбора: (очки за результат победителя, шаг на место)
FIELD = {"GW": (90, 14), "GL": (120, 16), "A": (50, 15), "C": (-30, 15), "E": (-110, 15)}
CALENDAR_CATS = ["GL", "A", "B", "C", "D", "E", "F"]
CAT_LABEL = {"GL": "GL — Континентальный тур «Золото» и равные ему", "A": "A — крупный международный",
             "B": "B — чемпионат страны (ЧРБ на стадионе)", "C": "C — международный старт",
             "D": "D — чемпионат РБ в помещении", "E": "E — республиканский старт", "F": "F — прочие внутренние"}


def _d(s: str) -> date:
    y, m, d = s.split("-")
    return date(int(y), int(m), int(d))


TARGETS = {
    "og28": {
        "name": "ОИ 2028, Лос-Анджелес", "short": "ОИ-2028", "year": 2028, "years": 2,
        "source": "https://stillmed.olympics.com/media/Documents/Olympic-Games/LA28/ATH-LA28-Qualification-System.pdf",
        "windows": {"main": ("2027-06-19", "2028-06-18"), "long": ("2026-12-19", "2028-06-18"),
                    "marathon": ("2026-11-01", "2028-04-30")},
        # вид: (норматив М, норматив Ж, квота у каждого пола)
        "events": {
            "run-100": (9.93, 10.96, 50), "run-200": (19.95, 22.25, 40), "run-400": (44.40, 49.90, 48),
            "run-800": (103.00, 117.00, 48), "run-1500": (210.00, 237.50, 45), "run-5000": (770.00, 874.00, 42),
            "run-10000": (1608.00, 1830.00, 27), "hurdles-110": (13.18, None, 40), "hurdles-100": (None, 12.58, 40),
            "hurdles-400": (48.00, 54.00, 40), "steeple-3000": (487.50, 546.00, 30), "high-jump": (2.32, 1.97, 32),
            "pole-vault": (5.90, 4.80, 32), "long-jump": (8.30, 6.90, 32), "triple-jump": (17.35, 14.50, 32),
            "shot-put": (21.50, 19.30, 32), "discus": (67.20, 65.00, 32), "hammer": (78.50, 74.00, 32),
            "javelin": (85.50, 63.80, 32), "combined-10": (8650, None, 24), "combined-7": (None, 6550, 24),
            "marathon": (7500.0, 8540.0, 70)},
    },
    "wch27": {
        "name": "ЧМ 2027, Пекин", "short": "ЧМ-2027", "year": 2027, "years": 1,
        "source": "https://assets.aws.worldathletics.org/document/6a156f9f527e379c9a3c765f.pdf",
        "windows": {"main": ("2026-08-23", "2027-08-22"), "long": ("2026-02-23", "2027-08-22"),
                    "marathon": ("2025-11-03", "2027-05-02")},
        "events": {
            "run-100": (9.95, 10.96, 48), "run-200": (20.07, 22.45, 48), "run-400": (44.45, 50.00, 48),
            "run-800": (103.00, 117.50, 56), "run-1500": (210.00, 238.00, 56), "run-5000": (770.00, 876.00, 42),
            "run-10000": (1608.00, 1840.00, 27), "hurdles-110": (13.18, None, 40), "hurdles-100": (None, 12.60, 40),
            "hurdles-400": (48.00, 54.00, 40), "steeple-3000": (488.00, 546.50, 36), "high-jump": (2.30, 1.96, 36),
            "pole-vault": (5.90, 4.75, 36), "long-jump": (8.25, 6.86, 36), "triple-jump": (17.35, 14.40, 36),
            "shot-put": (21.50, 19.30, 36), "discus": (67.20, 64.50, 36), "hammer": (78.30, 74.00, 36),
            "javelin": (85.50, 63.40, 36), "combined-10": (8620, None, 24), "combined-7": (None, 6550, 24),
            "marathon": (7560.0, 8600.0, 100)},
    },
}


def window(target: str, code: str) -> tuple[date, date]:
    w = TARGETS[target]["windows"]
    key = "marathon" if code == "marathon" else "long" if code in ("run-10000", "combined-10", "combined-7") else "main"
    return _d(w[key][0]), _d(w[key][1])


def k_of(code: str) -> int:
    return K_EVENT.get(code, 5)


# --- Очки WA (векторно) -------------------------------------------------------------------------------------------

def table(sex: str, code: str):
    """Таблица очков WA за результат: (результаты по возрастанию, очки) как массивы numpy; None — таблицы нет."""
    from apps.scoring.services.wa import _tables
    t = _tables().get((sex, code))
    if t is None:
        return None
    return np.asarray(t[0], dtype=float), np.asarray(t[1], dtype=float)


def to_points(tab, values, lower: bool):
    """Очки WA за результаты (как apps.scoring.services.wa.points, но для массива)."""
    marks, pts = tab
    v = np.asarray(values, dtype=float)
    if lower:
        i = np.searchsorted(marks, v - 1e-9, side="left")
        return np.where(i < len(pts), pts[np.minimum(i, len(pts) - 1)], 0.0)
    i = np.searchsorted(marks, v + 1e-9, side="right")
    return np.where(i > 0, pts[np.maximum(i - 1, 0)], 0.0)


def to_value(tab, score: float, lower: bool) -> float:
    """Результат, за который дают score очков (обратная таблица, приближённо)."""
    marks, pts = tab
    order = np.argsort(pts)
    return float(np.interp(score, pts[order], marks[order]))


# --- Пороги из мирового рейтинга ---------------------------------------------------------------------------------

def load_rankings(path: Path | None = None) -> dict[tuple[str, str], dict]:
    """{(вид, пол М/F): {"date", "list": [(страна, очки), ...]}} из wa_rankings.txt."""
    out = {}
    for line in (path or DATA / "wa_rankings.txt").read_text(encoding="utf-8").splitlines():
        if not line.strip() or line.startswith("#"):
            continue
        code, sex, day, rest = line.split(";", 3)
        bits = rest.split()
        out[(code, "F" if sex == "W" else sex)] = {"date": day, "list": [(bits[i], int(bits[i + 1]))
                                                                         for i in range(0, len(bits) - 1, 2)]}
    return out


def cutoff(ranking: list[tuple[str, int]], quota: int) -> dict:
    """Порог рейтинга: очки на месте quota в мировом списке без недопущенных стран и не больше трёх от страны.
    Если список короче — продолжаем прямой по последним 30 местам. σ — половина разницы очков между местами
    на 10% выше и ниже квоты (неопределённость: сколько мест уйдёт нормативщикам и отказам), не меньше 10."""
    per, scores = defaultdict(int), []
    for cc, s in ranking:
        if cc in EXCLUDED or per[cc] >= PER_COUNTRY:
            continue
        per[cc] += 1
        scores.append(s)
    if not scores:
        return {"mu": None, "sigma": None, "extrapolated": True, "n": 0}
    tail = scores[-30:]
    slope = (tail[0] - tail[-1]) / max(len(tail) - 1, 1)

    def at(pos: int) -> float:
        if pos <= len(scores):
            return float(scores[max(pos, 1) - 1])
        return scores[-1] - slope * (pos - len(scores))
    # прямую дальше чем на четверть списка не тянем (марафон: в сотне много кенийцев и эфиопов, после «трёх от
    # страны» остаётся мало) — берём позицию не дальше, а неопределённость шире
    short = quota > len(scores)
    pos = min(quota, int(len(scores) * 1.25))
    mu = at(pos)
    sigma = max(25.0 if short else 10.0, (at(math.floor(pos * 0.9)) - at(math.ceil(pos * 1.1))) / 2)
    return {"mu": round(mu, 1), "sigma": round(sigma, 1), "extrapolated": short, "n": len(scores)}


# --- Форма спортсмена ---------------------------------------------------------------------------------------------

def form(starts: list[tuple[date, float]], today: date, fam: str) -> dict | None:
    """starts: (дата, очки за результат) за последние 2 года. μ — EWMA, μ_peak — EWMA верхней половины,
    σ — разброс со сжатием к типичному для группы видов."""
    if not starts:
        return None
    ages = np.array([(today - d).days for d, _ in starts], dtype=float)
    pts = np.array([p for _, p in starts], dtype=float)
    w = 0.5 ** (ages / HALF_LIFE)
    mu = float((w * pts).sum() / w.sum())
    top = pts >= np.median(pts)
    peak = float((w[top] * pts[top]).sum() / w[top].sum())
    n = len(pts)
    s0 = SIGMA0.get(fam, 30.0)
    s2 = float(pts.var(ddof=1)) if n > 1 else 0.0
    sigma = math.sqrt(((n - 1) * s2 + SHRINK_K * s0 ** 2) / (n - 1 + SHRINK_K))
    return {"mu": mu, "peak": peak, "sigma": sigma, "n": n}


def category(level: str | None, indoor: bool | None, title: bool, intl_name: bool) -> str:
    """Категория старта WA по нашей разметке: ЧРБ — B (в зале D), международный — C, республиканский — E, прочие — F."""
    if title:
        return "D" if indoor else "B"
    if level == "intl" or intl_name:
        return "C"
    if indoor:
        return "F"
    return "E" if level == "national" else "F"


def placing_points(code: str, cat: str, place: int | None) -> int:
    if not place or place > 12:
        return 0
    return PLACING[placing_table(code)].get(cat, [0] * 12)[place - 1]


def ranking_score(perfs: list[float], k: int) -> tuple[float | None, int]:
    """Средние очки k лучших выступлений; None, если выступлений меньше k."""
    best = sorted(perfs, reverse=True)[:k]
    return (round(sum(best) / k, 1) if len(best) >= k else None), len(best)


# --- Розыгрыш ----------------------------------------------------------------------------------------------------

def seed_of(*parts) -> int:
    return zlib.crc32("|".join(map(str, parts)).encode())


def simulate(athlete: dict, ev: dict, calendar: dict[str, int], cut_z: np.ndarray, sims: int = SIMS) -> dict:
    """Один спортсмен в одном виде. athlete: form (μ, σ), base_value, changes (% изменения СБ по годам: список
    списков), places {кат: [места]}, past [(кат, очки результата, очки места)] — уже показанные в окне.
    ev: code, lower, tab, std_pts, cut_mu, cut_sigma, k. Возвращает массивы по розыгрышам."""
    rng = np.random.default_rng(seed_of(athlete["id"], ev["code"], ev["target"], sorted(calendar.items())))
    f = athlete["form"]
    mu, sigma = f["mu"], f["sigma"]
    tab, lower = ev["tab"], ev["lower"]
    v_mu = to_value(tab, mu, lower)
    # прогресс: по году на каждый год до окна; старты окна делятся поровну между годами
    steps = [np.asarray(ch, dtype=float)[rng.integers(0, len(ch), sims)] if ch else np.zeros(sims)
             for ch in athlete["changes"]]
    shifts, acc = [], np.zeros(sims)
    for st in steps:
        acc = acc + st
        shifts.append(to_points(tab, F.apply(v_mu, acc, lower), lower) - mu)
    cols_perf, cols_place, cols_std = [], [], []
    place_tab = PLACING[placing_table(ev["code"])]
    max_place = 8 if ev["code"] in ("run-100", "run-200", "run-400", "hurdles-110", "hurdles-100", "hurdles-400") else 12
    j = 0
    for cat in CALENDAR_CATS:
        n = int(calendar.get(cat, 0))
        for _ in range(n):
            shift = shifts[min(j * len(shifts) // max(sum(calendar.values()), 1), len(shifts) - 1)] if shifts else 0
            j += 1
            perf = np.maximum(mu + shift + rng.normal(0, sigma, sims), 0)
            if cat in OWN:
                pl = athlete["places"].get(cat) or athlete["places"].get("*") or [8]
                place = np.asarray(pl)[rng.integers(0, len(pl), sims)]
            else:
                top, step = FIELD[cat]
                level = ev["cut_mu"] + top
                rel = level - (perf + rng.normal(0, 20, sims))
                place = np.where(rel <= 0, 1, 1 + np.ceil(rel / step)).astype(int)
            place = np.minimum(place, 13)
            pts_row = np.array(place_tab.get(cat, [0] * 12) + [0], dtype=float)
            placing = np.where(place <= max_place, pts_row[np.clip(place - 1, 0, 12)], 0)
            cols_perf.append(perf)
            cols_place.append(placing)
            cols_std.append(cat in STD_CATS)
    std_hit = np.zeros(sims, dtype=bool)
    fixed = []
    for cat, p, pl in athlete.get("past", []):
        fixed.append(p + pl)
        if cat in STD_CATS and p >= ev["std_pts"]:
            std_hit[:] = True
    for perf, is_std in zip(cols_perf, cols_std):
        if is_std:
            std_hit |= perf >= ev["std_pts"]
    total = [p + q for p, q in zip(cols_perf, cols_place)] + [np.full(sims, x) for x in fixed]
    k = ev["k"]
    if len(total) >= k:
        m = np.stack(total, axis=1)
        top_k = -np.partition(-m, k - 1, axis=1)[:, :k]
        score = top_k.mean(axis=1)
        cut = ev["cut_mu"] + ev["cut_sigma"] * cut_z
        rank_hit = score >= cut
    else:
        score = np.full(sims, np.nan)
        rank_hit = np.zeros(sims, dtype=bool)
    return {"std": std_hit, "rank": rank_hit, "qual": std_hit | rank_hit, "score": score, "starts": len(total)}


def cap(results: dict, per_country: int = PER_COUNTRY) -> dict:
    """Не больше трёх от страны: в каждом розыгрыше сначала нормативщики (по очкам рейтинга), потом по рейтингу."""
    ids = list(results)
    if not ids:
        return {}
    key = np.stack([np.where(results[i]["qual"], results[i]["std"] * 1e5 + np.nan_to_num(results[i]["score"]), -1)
                    for i in ids])
    order = np.argsort(-key, axis=0)[:per_country]
    sel = np.zeros_like(key, dtype=bool)
    np.put_along_axis(sel, order, True, axis=0)
    sel &= key >= 0
    return {i: float(sel[n].mean()) for n, i in enumerate(ids)}


def zone(p: float | None) -> tuple[str, str]:
    p = p or 0.0
    for code, label, low in ZONES:
        if p > low or low == 0.0:
            return code, label
    return "out", "Вне зоны"


def hist_range(scores: list[np.ndarray], cut_mu: float) -> tuple[float, float]:
    """Общая шкала для нескольких распределений (нынешний и открытый календарь), чтобы столбики совпадали."""
    s = np.concatenate([x[~np.isnan(x)] for x in scores]) if scores else np.array([])
    if not len(s):
        return cut_mu - 30, cut_mu + 30
    return float(min(np.percentile(s, 0.5), cut_mu - 30)), float(max(np.percentile(s, 99.5), cut_mu + 30))


def histogram(score: np.ndarray, cut_mu: float, bins: int = 24, rng: tuple | None = None) -> dict | None:
    s = score[~np.isnan(score)]
    if not len(s):
        return None
    lo, hi = rng or hist_range([score], cut_mu)
    counts, edges = np.histogram(np.clip(s, lo, hi), bins=bins, range=(lo, hi))
    return {"labels": [round((edges[i] + edges[i + 1]) / 2) for i in range(bins)],
            "counts": [round(c / len(score) * 100, 2) for c in counts], "cut": cut_mu,
            "median": round(float(np.median(s))), "lo": round(float(np.percentile(s, 10))),
            "hi": round(float(np.percentile(s, 90)))}


def open_calendar(cal: dict[str, int]) -> dict[str, int]:
    """«Дефицит календаря»: внутренние старты F заменены международными C."""
    out = dict(cal)
    out["C"] = out.get("C", 0) + out.pop("F", 0)
    return out


def compact(changes: list[float], n: int = 101) -> list[float]:
    """Распределение изменений сжато до n квантилей: розыгрыш из них почти тот же, а хранить в кэше легко."""
    if not changes:
        return []
    return [round(F.quantile(changes, i / (n - 1)), 3) for i in range(n)]


def run_event(ev: dict, inputs: dict, sims: int = SIMS, calendars: dict | None = None) -> dict:
    """Розыгрыш всех белорусов вида: текущий календарь и «открытый» (F → C), затем не больше трёх от страны.
    calendars — замена календаря отдельным спортсменам (конструктор календаря)."""
    ev = dict(ev, tab=table(ev["sex"], ev["code"]))
    cut_z = np.random.default_rng(seed_of(ev["target"], ev["code"], ev["sex"])).standard_normal(sims)
    res, res_open = {}, {}
    for a, inp in inputs.items():
        cal = (calendars or {}).get(a, inp["calendar"])
        ath = dict(inp, id=a)
        res[a] = simulate(ath, ev, cal, cut_z, sims)
        res_open[a] = simulate(ath, ev, open_calendar(cal), cut_z, sims)
    sel, sel_open = cap(res), cap(res_open)
    out = {}
    for a in inputs:
        r, ro = res[a], res_open[a]
        z = zone(sel[a])
        rng = hist_range([r["score"], ro["score"]], ev["cut_mu"])
        out[a] = {"p_std": float(r["std"].mean()), "p_rank": float(r["rank"].mean()), "p_qual": float(r["qual"].mean()),
                  "p_open": float(ro["qual"].mean()), "p_sel": sel[a], "p_sel_open": sel_open[a],
                  "deficit": round(sel_open[a] - sel[a], 3), "zone": z[0], "zone_label": z[1],
                  "score_med": None if np.isnan(r["score"]).all() else round(float(np.nanmedian(r["score"]))),
                  "starts_window": r["starts"], "hist": histogram(r["score"], ev["cut_mu"], rng=rng),
                  "hist_open": histogram(ro["score"], ev["cut_mu"], rng=rng)}
    return out


# --- Данные из базы ----------------------------------------------------------------------------------------------

def today() -> date:
    return date.today()


def qualify(target: str) -> dict:
    return _qualify(target, today().isoformat())


@cached("qualify")
def _qualify(target: str, day: str) -> dict:
    return build(target, _d(day))


def load_candidates(target: str, now: date) -> dict:
    """Кандидаты по видам, их старты за 2 года и всё нужное для розыгрыша."""
    import re

    from apps.athletes.models import Athlete, ProtocolResult, is_hand_timed
    from apps.athletes.services.national_titles import NOT_TITLE, TITLE

    from .progress import fmt, squads

    t = TARGETS[target]
    base = F.default_target() - 1
    series, meta, disciplines = F.load_series()
    yearly = F.build_cells(series, meta, base + 1)
    by_code = {}
    for d in disciplines.values():
        if d.code in t["events"]:
            by_code.setdefault(d.code, d)
    groups = defaultdict(list)
    for (a, d_id, impl), pts in series.items():
        d = disciplines[d_id]
        if impl or d.code not in t["events"] or by_code[d.code].pk != d_id:
            continue
        recent = [pts[y].value for y in (base - 1, base) if y in pts]
        if recent:
            lower = d.lower_is_better
            groups[(d.code, meta[(a, d_id)][1])].append((min(recent) if lower else max(recent), a, pts))
    picked = {}
    for (code, sex), lst in groups.items():
        m, w, quota = t["events"][code]
        std = m if sex == "M" else w
        if std is None:
            continue
        lower = by_code[code].lower_is_better
        lst.sort(key=lambda x: x[0] if lower else -x[0])
        picked[(code, sex)] = [(a, pts, best) for i, (best, a, pts) in enumerate(lst)
                               if i < TOP or -F.change(std, best, lower) <= NEAR]
    ids = {a for v in picked.values() for a, _, _ in v}
    since = now - timedelta(days=730)
    starts = defaultdict(list)
    intl = re.compile(r"росси|москв|санкт|казан|сочи|international|междунар|кубок мира|чемпионат европы", re.I)
    qs = (ProtocolResult.objects.filter(athlete_id__in=ids, date__gte=since, date__lte=now,
                                        discipline_id__in=[d.pk for d in by_code.values()], implement="")
          .exclude(value=None).exclude(wind__gt=2)
          .values_list("athlete_id", "discipline_id", "date", "value", "result", "competition", "round", "place",
                       "archive_competition__level", "archive_competition__indoor"))
    for a, d_id, day, value, result, comp, rnd, place, level, indoor in qs.iterator(chunk_size=5000):
        d = disciplines[d_id]
        if is_hand_timed(d, result):
            continue
        title = bool(TITLE.search(comp or "")) and not NOT_TITLE.search(comp or "")
        if indoor is None:
            indoor = day.month in (11, 12, 1, 2, 3) and d.code not in ("marathon",)
        cat = category(level, indoor, title, bool(intl.search(comp or "")))
        final = not rnd or rnd.lower().startswith(("фин", "f"))
        starts[(a, d.code)].append((day, float(value), cat, place if final else None))
    team = squads()
    people = {x.pk: x for x in Athlete.objects.filter(pk__in=ids).select_related("region")}
    return {"picked": picked, "starts": starts, "by_code": by_code, "meta": meta, "base": base, "yearly": yearly,
            "team": team, "people": people, "series": series, "fmt": fmt}


def calendar_of(st: list, now: date, factor: float) -> dict[str, int]:
    """Сколько стартов какой категории будет в окне: как за последний год, умножить на длину окна (в сезонах).
    Нет стартов за год — календарь пустой (шанс считается только по уже показанным в окне), задать его можно
    в конструкторе."""
    year = [c for day, _v, c, _p in st if (now - day).days <= 365]
    if not year:
        return {}
    cnt = defaultdict(int)
    for c in year:
        cnt["C" if c not in CALENDAR_CATS else c] += 1
    cal = {c: int(round(n * factor)) for c, n in cnt.items()}
    if sum(cal.values()) < 1:
        cal["F"] = 1
    return cal


def build(target: str, now: date, sims: int = SIMS) -> dict:
    t = TARGETS[target]
    src = load_candidates(target, now)
    rankings = load_rankings()
    fmt, base, yearly, meta = src["fmt"], src["base"], src["yearly"], src["meta"]
    events, rows = [], []
    order = list(t["events"])
    for (code, sex), lst in sorted(src["picked"].items(), key=lambda kv: (order.index(kv[0][0]), kv[0][1] != "M")):
        d = src["by_code"][code]
        lower = d.lower_is_better
        m, w, quota = t["events"][code]
        std = m if sex == "M" else w
        tab = table(sex, code)
        if tab is None:
            continue
        start, end = window(target, code)
        rk = rankings.get((code, sex))
        cut = cutoff(rk["list"], quota) if rk else {"mu": None, "sigma": None, "extrapolated": True, "n": 0}
        if cut["mu"] is None:
            continue
        std_pts = float(to_points(tab, [std], lower)[0])
        ev = {"code": code, "sex": sex, "target": target, "lower": lower, "tab": tab, "std_pts": std_pts,
              "cut_mu": cut["mu"], "cut_sigma": cut["sigma"], "k": k_of(code)}
        future_days = max((end - max(start, now)).days, 0)
        factor = max(1.0, future_days / 365) if future_days else 0.0
        years = max(1, end.year - base - (0 if end.month >= 5 else 1))   # сезонов прогресса до конца окна
        info = {}
        for a, pts, best in lst:
            st = src["starts"].get((a, code), [])
            fam, sx, by, _ = meta[(a, d.pk)]
            p_scores = to_points(tab, [v for _d, v, _c, _p in st], lower) if st else []
            f = form([(day, float(p)) for (day, *_), p in zip(st, p_scores)], now, fam)
            x = src["people"][a]
            ys = src["team"].get(a, {})
            row = {"athlete": a, "name": x.full_name, "region": x.region.name if x.region else "",
                   "squad": ys.get(base + 1) or ys.get(base, ""), "birth": by, "age": t["year"] - by, "sex": sex,
                   "code": code, "discipline": d.pk, "best": fmt(best, d.unit),
                   "gap": round(-F.change(std, best, lower), 2), "starts2y": len(st)}
            if f is None:
                continue
            perfs = [float(p) + placing_points(code, c, pl) for (day, _v, c, pl), p in zip(st, p_scores)
                     if (now - day).days <= 365]
            score_now, n_now = ranking_score(perfs, ev["k"])
            row.update(mu=round(f["mu"]), peak=round(f["peak"]), sigma=round(f["sigma"], 1), n_form=f["n"],
                       mu_result=fmt(to_value(tab, f["mu"], lower), d.unit),
                       peak_result=fmt(to_value(tab, f["peak"], lower), d.unit),
                       score_now=score_now, n_now=n_now, k=ev["k"],
                       inactive=not any((now - day).days <= 365 for day, *_ in st),
                       to_cut=round(score_now - cut["mu"], 1) if score_now is not None else None)
            places = defaultdict(list)
            for _day, _v, c, pl in st:
                if pl and c in OWN:
                    places[c].append(min(pl, 13))
            rank = pts[base].rank if base in pts else 0
            for c in ("B", "D"):
                if not places.get(c) and rank:
                    places[c] = [min(rank, 13)]
            if not places.get("F") and rank:
                places["F"] = [1 if rank <= 3 else min(rank, 13)]
            if not places.get("E") and rank:
                places["E"] = [min(rank, 13)]
            changes = []
            if base in pts:
                feats = F.series_features(pts, base, lower)
                for k in range(years):
                    ch, _ = yearly.lookup(F.keys(fam, sx, base + 1 + k - by, *feats))
                    changes.append(compact(ch))
            past = [(c, float(p), placing_points(code, c, pl)) for (day, _v, c, pl), p in zip(st, p_scores)
                    if start <= day <= end]
            row["inp"] = {"form": f, "changes": changes, "places": dict(places), "past": past,
                          "calendar": calendar_of(st, now, factor) if factor else {}}
            info[a] = row
        ev_inp = {k: v for k, v in ev.items() if k != "tab"}
        out = run_event(ev_inp, {a: r["inp"] for a, r in info.items()}, sims=sims)
        for a, row in info.items():
            row.update(out[a])
            row["calendar"] = row["inp"]["calendar"]
        ranked = sorted(info.values(), key=lambda r: (-r["p_sel"], -(r.get("score_now") or 0)))
        rows += ranked
        events.append({"code": code, "sex": sex, "discipline": d.pk, "name": d.name, "std": fmt(std, d.unit),
                       "inp": ev_inp,
                       "std_pts": round(std_pts), "quota": quota, "cut_mu": cut["mu"], "cut_sigma": cut["sigma"],
                       "cut_extrapolated": cut["extrapolated"], "cut_date": rk["date"], "k": ev["k"],
                       "window": f"{start:%d.%m.%Y} – {end:%d.%m.%Y}", "n": len(ranked),
                       "expected": round(sum(r["p_sel"] for r in ranked), 2),
                       "expected_open": round(sum(r["p_sel_open"] for r in ranked), 2),
                       "leader_name": ranked[0]["name"] if ranked else ""})
    return {"target": target, "name": t["name"], "short": t["short"], "source": t["source"], "base": base,
            "today": now.isoformat(), "sims": sims, "events": events, "rows": rows,
            "expected": round(sum(e["expected"] for e in events), 1),
            "expected_open": round(sum(e["expected_open"] for e in events), 1),
            "validation": validate(rows)}


# --- Проверка: наши «теневые» очки против официального рейтинга WA ----------------------------------------------

def load_official(path: Path | None = None) -> list[dict]:
    """Официальные очки рейтинга WA у белорусов (часть списка, по видам): вид;пол;дата;Фамилия Имя очки;..."""
    p = path or DATA / "wa_blr_scores.txt"
    out = []
    if not p.exists():
        return out
    for line in p.read_text(encoding="utf-8").splitlines():
        if not line.strip() or line.startswith("#"):
            continue
        code, sex, day, *people = line.split(";")
        for item in people:
            name, score = item.rsplit(" ", 1)
            out.append({"code": code, "sex": "F" if sex == "W" else sex, "date": day, "name": name.strip(),
                        "score": int(score)})
    return out


_LAT = str.maketrans({"а": "a", "б": "b", "в": "v", "г": "h", "д": "d", "е": "e", "ё": "e", "ж": "zh", "з": "z",
                      "и": "i", "й": "i", "к": "k", "л": "l", "м": "m", "н": "n", "о": "a", "п": "p", "р": "r",
                      "с": "s", "т": "t", "у": "u", "ф": "f", "х": "h", "ц": "ts", "ч": "ch", "ш": "sh", "щ": "sh",
                      "ъ": "", "ы": "y", "ь": "", "э": "e", "ю": "iu", "я": "ia", "і": "i", "ў": "u"})


def skeleton(surname: str) -> str:
    """Грубый «скелет» фамилии для сравнения кириллицы с латиницей паспорта: гласные о/а одинаковы, г = h,
    окончания -ов/-ев = -au/-ou."""
    s = surname.lower().translate(_LAT)
    for a, b in (("kh", "h"), ("g", "h"), ("o", "a"), ("y", "i"), ("ou", "au"), ("ev", "au"), ("av", "au"),
                 ("w", "u"), ("ei", "e")):
        s = s.replace(a, b)
    return s


def validate(rows: list[dict]) -> dict:
    """MAE между нашими очками рейтинга «сейчас» и официальными у тех, кого удалось сопоставить по фамилии."""
    from difflib import SequenceMatcher
    pairs = []
    for o in load_official():
        cands = [r for r in rows if r["code"] == o["code"] and r["sex"] == o["sex"] and r.get("score_now")]
        if not cands:
            continue
        target = skeleton(o["name"].split()[0])
        best = max(cands, key=lambda r: SequenceMatcher(None, skeleton(r["name"].split()[0]), target).ratio())
        ratio = SequenceMatcher(None, skeleton(best["name"].split()[0]), target).ratio()
        if ratio >= 0.7:
            pairs.append({"code": o["code"], "sex": o["sex"], "official_name": o["name"], "name": best["name"],
                          "official": o["score"], "ours": best["score_now"],
                          "diff": round(best["score_now"] - o["score"], 1)})
    mae = round(sum(abs(p["diff"]) for p in pairs) / len(pairs), 1) if pairs else None
    return {"pairs": pairs, "mae": mae, "within15": sum(abs(p["diff"]) <= 15 for p in pairs)}


def age_curve(fams=("sprint", "endurance", "jumps", "vertical", "throws", "combined")) -> list[dict]:
    """Медиана изменения СБ за год по возрасту 18–23 (из тех же групп похожих случаев)."""
    series, meta, _ = F.load_series()
    cells = F.build_cells(series, meta, F.default_target())
    out = []
    for age in range(18, 24):
        row = {"age": age}
        for fam in fams:
            v = cells.data.get((fam, str(age), "≤2", "flat", "top8")) or cells.data.get((fam, str(age), "≤2", "top8"))
            v = sorted(v) if v else []
            row[fam] = round(F.quantile(v, 0.5), 1) if len(v) >= 20 else None
        out.append(row)
    return out
