"""Только чтение: проверка прогноза чемпионата РБ в помещении на настоящей базе. Ничего не записывает.
Код модели вставлен целиком: на сервере пока нет apps/analytics/champ_forecast.py (PR #159 не слит)."""
DRY = True

import time
from django.utils import timezone

# ---- модель (копия apps/analytics/champ_forecast.py) ----



import math
import random
import re
import statistics
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, timedelta

from apps.analytics.forecast import Cells, apply, change, family, quantile

# Программа чемпионата РБ в помещении
EVENTS = ["run-60", "run-200-sh", "run-400-sh", "run-800-sh", "run-1500-sh", "run-3000-sh", "hurdles-60",
          "high-jump", "pole-vault", "long-jump", "triple-jump", "shot-put"]
FIELD_SIZE = 12            # участников в «вероятной заявке», пока настоящей нет
MIN_CELL = 30              # меньше похожих случаев — берём более общую группу
SIMS = 5000                # розыгрышей на странице
SIMS_BACKTEST = 1500       # розыгрышей при проверке на прошлых годах
GRID = {"high-jump": 0.03, "pole-vault": 0.05}   # шаг подъёма планки (вертикальные прыжки)
NOT_SENIOR = re.compile(r"U\s?\d\d|молод|юниор|юнош|ветеран", re.I)
# Название чемпионата в протоколах бывает разным: «Чемпионат РБ», «… Республики Беларусь», «Открытый чемпионат Беларуси
# … в помещении» (2019, 2020, 2023). Многоборья, первенства, области и города — не он.
TITLE = re.compile(r"чемпионат\w*\s+(рб|республики\s+беларусь|беларуси)\b", re.I)
NOT_TITLE = re.compile(r"первенств|многобор|метани|ветеран|надежды|област|г\.\s*(минск|брест)|города", re.I)
INDOOR = re.compile(r"помещени|панорам", re.I)
WA_TITLE = re.compile(r"^Belarus Indoor Championships", re.I)
FIRST_YEAR = 2010


# --- Чистые функции ---------------------------------------------------------------------------------------------------

def better(a: float, b: float, lower: bool) -> bool:
    return a < b if lower else a > b


def best(values, lower: bool):
    values = list(values)
    if not values:
        return None
    return min(values) if lower else max(values)


def winter_start(day: date) -> date:
    """Начало зимнего сезона, к которому относится день: 1 ноября."""
    return date(day.year if day.month >= 11 else day.year - 1, 11, 1)


@dataclass
class Form:
    base: float              # от чего считаем: СБ зимы или лучший за 12 месяцев
    source: str              # "winter" | "year"
    starts: int              # стартов зимой
    sb: float | None         # СБ зимы
    pb: float | None         # ЛР до дня старта


def form(history: list[tuple[date, float]], asof: date, lower: bool) -> Form | None:
    """Форма на день asof (не включая его) по ряду (день, результат)."""
    before = [(d, v) for d, v in history if d < asof]
    if not before:
        return None
    ws = winter_start(asof)
    winter = [v for d, v in before if d >= ws]
    year = [v for d, v in before if d >= asof - timedelta(days=365)]
    pb = best((v for _, v in before), lower)
    sb = best(winter, lower)
    if sb is not None:
        return Form(sb, "winter", len(winter), sb, pb)
    if year:
        return Form(best(year, lower), "year", 0, None, pb)
    return None


def starts_band(n: int) -> str:
    return "0" if n == 0 else "1" if n == 1 else "2–3" if n <= 3 else "4+"


def rank_band(rank: int) -> str:
    """Место в заявке по форме: фавориты ведут себя на чемпионате иначе, чем замыкающие."""
    return "1–3" if rank <= 3 else "4–8" if rank <= 8 else "9+"


def keys(fam: str, sex: str, f: Form, rank: int) -> list[tuple]:
    s, st, rk = f.source, starts_band(f.starts), rank_band(rank)
    return [(fam, sex, s, st, rk), (fam, s, st, rk), (fam, s, rk), (fam, s), (fam,)]


class Fails:
    """Доля участников без результата (сход, NM, DQ) по группам похожих случаев."""

    def __init__(self, min_cell: int = MIN_CELL):
        self.min_cell = min_cell
        self.data: dict[tuple, list[int]] = defaultdict(lambda: [0, 0])

    def add(self, ks: list[tuple], failed: bool) -> None:
        for k in ks[2:]:                       # без пола и числа стартов: сходов мало
            self.data[k][0] += failed
            self.data[k][1] += 1

    def rate(self, ks: list[tuple]) -> float:
        for k in ks[2:]:
            f, n = self.data.get(k, (0, 0))
            if n >= self.min_cell:
                return f / n
        f, n = self.data.get(ks[-1], (0, 0))
        return f / n if n else 0.05


def bandwidth(changes: list[float]) -> float:
    """Сглаживание (правило Сильвермана): похожих случаев конечное число, а результат — непрерывный."""
    n = len(changes)
    if n < 2:
        return 0.5
    sd = statistics.pstdev(changes)
    iqr = quantile(changes, 0.75) - quantile(changes, 0.25)
    spread = min(sd, iqr / 1.34) if iqr > 0 else sd
    return max(0.9 * spread * n ** -0.2, 0.05)


def round_mark(value: float, code: str, lower: bool) -> float:
    """Время — вверх до 0,01, метры — вниз до 0,01, высота и шест — вниз до сетки подъёма планки."""
    if code in GRID:
        step = GRID[code]
        return math.floor(value / step + 1e-9) * step
    if lower:
        return math.ceil(value * 100 - 1e-6) / 100
    return math.floor(value * 100 + 1e-6) / 100


@dataclass
class Entrant:
    athlete: int
    form: Form
    changes: list[float]
    fail: float
    sb_rank: int                     # место в сезонном рейтинге (СБ зимы, без него — после всех по 12 месяцам)
    samples: list = field(default_factory=list)


def simulate(entrants: list[Entrant], code: str, lower: bool, sims: int = SIMS, seed: int = 1,
             keep: int = 600, shocks: list[float] | None = None) -> dict:
    """Розыгрыш чемпионата sims раз. Возвращает по участнику вероятности мест, ЛР, квантили результата
    и сводку: победитель, 3-е место, индекс сенсации."""
    rnd = random.Random(seed)
    k = len(entrants)
    place = [[0, 0, 0] for _ in entrants]
    pb_hits = [0] * k
    vals: list[list[float]] = [[] for _ in entrants]
    winners, thirds = [], []
    sensations = 0
    bws = [bandwidth(e.changes) for e in entrants]
    for _ in range(sims):
        marks = []
        shock = shocks[rnd.randrange(len(shocks))] if shocks else 0.0
        for i, e in enumerate(entrants):
            if not e.changes or rnd.random() < e.fail:
                continue
            pct = shock + e.changes[rnd.randrange(len(e.changes))] + rnd.gauss(0, bws[i])
            v = round_mark(apply(e.form.base, pct, lower), code, lower)
            vals[i].append(v)
            if e.form.pb is not None and better(v, e.form.pb, lower):
                pb_hits[i] += 1
            marks.append((v if lower else -v, rnd.random(), i))      # равенство — жребий
        marks.sort()
        for p, (_, _, i) in enumerate(marks[:3]):
            place[i][p] += 1
        if marks:
            winners.append(abs(marks[0][0]))
        if len(marks) >= 3:
            thirds.append(abs(marks[2][0]))
            if any(entrants[i].sb_rank > 3 for _, _, i in marks[:3]):
                sensations += 1
    rows = []
    for i, e in enumerate(entrants):
        v = sorted(vals[i])
        q = (lambda x: quantile(v, x)) if v else (lambda x: None)
        if lower:
            lo, hi = q(0.95), q(0.05)          # 90%: худшая и лучшая граница
        else:
            lo, hi = q(0.05), q(0.95)
        rows.append({"athlete": e.athlete, "mu": q(0.5), "sigma": statistics.pstdev(v) if len(v) > 1 else None,
                     "lo": lo, "hi": hi, "p1": place[i][0] / sims, "p2": place[i][1] / sims,
                     "p3": place[i][2] / sims, "podium": sum(place[i]) / sims, "pb": pb_hits[i] / sims,
                     "fail": 1 - len(v) / sims, "sb_rank": e.sb_rank,
                     "sample": v[::max(1, len(v) // keep)] if v else []})
    winners.sort()
    thirds.sort()
    if not lower:
        winners.reverse()
        thirds.reverse()
    summary = {"winner": quantile(winners, 0.5) if winners else None,
               "third": quantile(thirds, 0.5) if thirds else None,
               # 25–75%: в «хорошую» и «плохую» половину
               "third_lo": quantile(thirds, 0.75) if thirds else None,
               "third_hi": quantile(thirds, 0.25) if thirds else None,
               "sensation": sensations / sims, "sims": sims}
    return {"rows": rows, "summary": summary}


def density(sample: list[float], grid: list[float]) -> list[float]:
    """Плотность распределения результата (гауссово ядро) на сетке."""
    if len(sample) < 2:
        return [0.0] * len(grid)
    sd = statistics.pstdev(sample) or 0.01
    h = max(1.06 * sd * len(sample) ** -0.2, 1e-3)
    c = 1 / (len(sample) * h * math.sqrt(2 * math.pi))
    return [c * sum(math.exp(-0.5 * ((x - s) / h) ** 2) for s in sample) for x in grid]


# --- Обучение и проверка на прошлых чемпионатах ---------------------------------------------------------------------

@dataclass
class Champ:
    """Прошедший чемпионат в одном виде: участники и их итог (результат или None — сход, NM, DQ), место в финале."""
    year: int
    code: str
    sex: str
    day: date
    results: dict[int, float | None]
    places: dict[int, int]           # 1, 2, 3… среди спортсменов базы


def field_of(histories: dict[int, list], athletes, asof: date, lower: bool) -> list[tuple[int, Form, int, int]]:
    """Участники с формой, местом в заявке по форме и местом в сезонном рейтинге."""
    forms = [(a, form(histories.get(a, []), asof, lower)) for a in athletes]
    forms = [(a, f) for a, f in forms if f]
    by_base = sorted(forms, key=lambda x: x[1].base if lower else -x[1].base)
    by_sb = sorted(forms, key=lambda x: (x[1].sb is None, (x[1].sb or x[1].base) if lower else -(x[1].sb or x[1].base)))
    sb_rank = {a: i for i, (a, _) in enumerate(by_sb, 1)}
    return [(a, f, i, sb_rank[a]) for i, (a, f) in enumerate(by_base, 1)]


def train(champs: list[Champ], histories: dict, lower_of: dict, until: int, min_cell: int = MIN_CELL, lead: int = 0):
    """Похожие случаи из всех чемпионатов раньше until. lead — за сколько дней до старта делается прогноз:
    форма на прошлых чемпионатах берётся за столько же дней до них (в декабре зимних стартов ещё нет, и модель
    учится именно на таких декабрьских прогнозах)."""
    cells, fails = Cells(min_cell), Fails(min_cell)
    shocks: dict[str, list[float]] = defaultdict(list)
    for c in champs:
        if c.year >= until:
            continue
        lower = lower_of[c.code]
        fam = family_of(c.code)
        done = []
        for a, f, rank, _ in field_of(histories[c.code], c.results, c.day - timedelta(days=lead), lower):
            ks = keys(fam, c.sex, f, rank)
            fact = c.results[a]
            fails.add(ks, fact is None)
            if fact is not None:
                done.append((ks, change(f.base, fact, lower)))
        # общий для всех сдвиг этого чемпионата (дорожка, день, пик формы к старту) — отдельно от личного:
        # в розыгрыше он одинаков для всех участников, поэтому результат 3-го места гуляет как на деле
        shock = statistics.median(p for _, p in done) if len(done) >= 4 else 0.0
        if len(done) >= 4:
            shocks[fam].append(shock)
        for ks, p in done:
            cells.add(ks, p - shock)
    for v in shocks.values():
        v.sort()
    return cells, fails, dict(shocks)


def family_of(code: str) -> str:
    if code.startswith(("run-", "hurdles-")):
        dist = int(re.sub(r"\D", "", code.split("-")[1]) or 0)
        return family("run", dist)
    return {"high-jump": "vertical", "pole-vault": "vertical", "long-jump": "jumps", "triple-jump": "jumps",
            "shot-put": "throws"}.get(code, code)


def entrants_for(field: list, cells: Cells, fails: Fails, code: str, sex: str) -> list[Entrant]:
    out = []
    for a, f, rank, sb_rank in field:
        ks = keys(family_of(code), sex, f, rank)
        changes, _ = cells.lookup(ks)
        out.append(Entrant(a, f, changes, fails.rate(ks), sb_rank))
    return out


def backtest(champs: list[Champ], histories: dict, lower_of: dict, years: list[int], sims: int = SIMS_BACKTEST,
             min_cell: int = MIN_CELL, lead: int = 0) -> dict:
    """Для каждого года — модель только на прошлых чемпионатах; сравнение с правилом «медали по СБ сезона»."""
    t = defaultdict(float)
    buckets = defaultdict(lambda: [0.0, 0, 0])          # вероятность подиума: сумма, участников, медалистов
    per_year = defaultdict(lambda: defaultdict(float))
    for y in years:
        cells, fails, shocks = train(champs, histories, lower_of, y, min_cell, lead)
        if not cells.data:
            continue
        for c in champs:
            if c.year != y or len(c.places) < 3:
                continue
            lower = lower_of[c.code]
            fld = field_of(histories[c.code], c.results, c.day - timedelta(days=lead), lower)
            if len(fld) < 4:
                continue
            ents = entrants_for(fld, cells, fails, c.code, c.sex)
            sim = simulate(ents, c.code, lower, sims, seed=y, shocks=shocks.get(family_of(c.code)))
            medal = {a for a, p in c.places.items() if p <= 3}
            winner = next((a for a, p in c.places.items() if p == 1), None)
            rows = sim["rows"]
            fav = max(rows, key=lambda r: r["p1"])["athlete"]
            by_sb = sorted(rows, key=lambda r: r["sb_rank"])
            model_top3 = {r["athlete"] for r in sorted(rows, key=lambda r: -r["podium"])[:3]}
            sb_top3 = {r["athlete"] for r in by_sb[:3]}
            third = next((c.results[a] for a, p in c.places.items() if p == 3), None)
            s = sim["summary"]
            for tt in (t, per_year[y]):
                tt["events"] += 1
                tt["fav"] += fav == winner
                tt["sb_fav"] += by_sb[0]["athlete"] == winner
                tt["medals"] += len(model_top3 & medal)
                tt["sb_medals"] += len(sb_top3 & medal)
                tt["sens_p"] += s["sensation"]
                tt["sens"] += any(r["sb_rank"] > 3 for r in rows if r["athlete"] in medal)
                if third is not None and s["third"] is not None:
                    lo, hi = sorted((s["third_lo"], s["third_hi"]))
                    tt["third_n"] += 1
                    tt["third_in"] += lo - 1e-9 <= third <= hi + 1e-9
                    tt["third_err"] += abs(change(third, s["third"], lower))
            for r in rows:
                fact = c.results.get(r["athlete"])
                bk = min(int(r["podium"] * 10), 9)
                buckets[bk][0] += r["podium"]
                buckets[bk][1] += 1
                buckets[bk][2] += r["athlete"] in medal
                t["brier"] += (r["podium"] - (r["athlete"] in medal)) ** 2
                t["brier_sb"] += ((r["athlete"] in sb_top3) - (r["athlete"] in medal)) ** 2
                t["people"] += 1
                if fact is not None and r["lo"] is not None:
                    lo, hi = sorted((r["lo"], r["hi"]))
                    t["in90_n"] += 1
                    t["in90"] += lo - 1e-9 <= fact <= hi + 1e-9
    if not t["events"]:
        return {}

    def pct(a, b):
        return round(t[a] / t[b] * 100) if t[b] else None

    n = t["events"]
    return {"events": int(n), "fav": pct("fav", "events"), "sb_fav": pct("sb_fav", "events"),
            "medals": round(t["medals"] / n, 2), "sb_medals": round(t["sb_medals"] / n, 2),
            "third_in": pct("third_in", "third_n"), "third_err": round(t["third_err"] / t["third_n"], 2) if t["third_n"] else None,
            "in90": pct("in90", "in90_n"), "sens_p": round(t["sens_p"] / n * 100), "sens": pct("sens", "events"),
            "brier": round(t["brier"] / t["people"], 3), "brier_sb": round(t["brier_sb"] / t["people"], 3),
            "years": [{"year": y, "events": int(v["events"]), "fav": round(v["fav"] / v["events"] * 100),
                       "medals": round(v["medals"] / v["events"], 2), "sb_medals": round(v["sb_medals"] / v["events"], 2)}
                      for y, v in sorted(per_year.items()) if v["events"]],
            "calibration": [{"bucket": f"{b * 10}–{b * 10 + 10}%", "n": v[1], "p": round(v[0] / v[1] * 100),
                             "fact": round(v[2] / v[1] * 100)} for b, v in sorted(buckets.items()) if v[1]]}


# --- Данные из базы --------------------------------------------------------------------------------------------------

def is_title(comp: str, day: date, source: str) -> bool:
    """Взрослый чемпионат РБ в помещении. WA/EA — «Belarus Indoor Championships» (берётся, только если протокола
    этого года в базе нет: 2011–2013, 2015–2017)."""
    comp = comp or ""
    if source in ("WA", "EA"):
        return bool(WA_TITLE.search(comp)) and not NOT_SENIOR.search(comp) and "Combined" not in comp
    return (bool(TITLE.search(comp)) and not NOT_TITLE.search(comp) and not NOT_SENIOR.search(comp)
            and (bool(INDOOR.search(comp)) or day.month <= 3))


def load() -> tuple[dict, list[Champ], dict]:
    """Ряды результатов {код вида: {(спортсмен, пол)...}}: histories[code][athlete] = [(день, результат)],
    прошедшие чемпионаты и {код: (Discipline)}."""
    from apps.athletes.models import Athlete, ProtocolResult, is_hand_timed
    from apps.competitions.models import Discipline

    disciplines = {d.code: d for d in Discipline.objects.filter(code__in=EVENTS)}
    by_id = {d.pk: d for d in disciplines.values()}
    people = dict(Athlete.objects.exclude(status=Athlete.Status.GUEST).values_list("pk", "sex"))
    histories: dict = {code: defaultdict(list) for code in disciplines}
    rows = defaultdict(lambda: defaultdict(list))      # (год, код, пол) -> спортсмен -> [(раунд, значение, место, день)]
    qs = (ProtocolResult.objects.filter(discipline_id__in=list(by_id), implement="")
          .values_list("athlete_id", "discipline_id", "date", "value", "result", "round", "place", "competition",
                       "source", "event_label"))
    titles = {}
    for a, d_id, day, value, result, rnd, place, comp, source, label in qs.iterator(chunk_size=20000):
        if a not in people:
            continue
        d = by_id[d_id]
        if value is not None:
            if is_hand_timed(d, result):
                continue
            histories[d.code][a].append((day, float(value)))
        if (label or "").startswith("[многоб.]") or day.year < FIRST_YEAR or day.month > 4:
            continue
        key = (comp, day.year, source in ("WA", "EA"))
        if key not in titles:
            titles[key] = is_title(comp, day, source)
        if not titles[key] or (result or "").upper().startswith("DNS"):
            continue
        rows[(day.year, d.code, people[a], source in ("WA", "EA"))][a].append(
            (rnd, None if value is None else float(value), place, day))
    # WA — только там, где протокола чемпионата нет (или от него в базе обрывок: меньше 3 участников)
    full = {k[:3] for k, v in rows.items() if not k[3] and len(v) >= 3}
    rows = {k[:3]: v for k, v in rows.items() if (not k[3] and (k[:3] in full or (*k[:3], True) not in rows))
            or (k[3] and k[:3] not in full)}
    for code in histories:
        for h in histories[code].values():
            h.sort()
    champs = []
    for (year, code, sex), athletes in rows.items():
        lower = disciplines[code].lower_is_better
        results, finals = {}, []
        day = min(x[3] for xs in athletes.values() for x in xs)
        for a, xs in athletes.items():
            fin = [x for x in xs if x[0] in ("", "финал")]
            marks = [x[1] for x in (fin or xs) if x[1] is not None]
            results[a] = best(marks, lower)
            if fin:
                pl = min((x[2] for x in fin if x[2]), default=None)
                finals.append((pl is None, pl or 0, (results[a] if lower else -results[a]) if results[a] is not None
                               else math.inf, a))
        finals.sort()
        places = {a: i for i, (_, _, v, a) in enumerate(finals, 1) if v != math.inf}
        champs.append(Champ(year, code, sex, day, results, places))
    champs.sort(key=lambda c: (c.year, c.code, c.sex))
    return {c: dict(h) for c, h in histories.items()}, champs, disciplines


def champ_years() -> list[int]:
    """Годы прошедших чемпионатов в базе."""
    from apps.analytics.services import cached

    return cached("champ_years")(lambda: sorted({c.year for c in load()[1]}))()


def target_year(held, today: date) -> int:
    """Ближайший чемпионат: если зимний чемпионат этого года уже прошёл (или уже апрель) — следующий год."""
    held = set(held)
    return today.year + 1 if today.month >= 4 or (today.year in held and today.month >= 3) else today.year


def upcoming(year: int):
    """Чемпионат РБ в помещении на портале (для заявки и даты), если уже заведён."""
    from apps.athletes.services.national_titles import INDOOR, TITLE
    from apps.competitions.models import Competition

    for c in Competition.objects.filter(start_date__year=year).order_by("start_date"):
        if TITLE.search(c.name) and (INDOOR.search(c.name) or c.is_indoor) and not NOT_SENIOR.search(c.name):
            return c
    return None


def usual_day(champs: list[Champ], year: int) -> date:
    """Дата, если чемпионата ещё нет на портале: обычный день прошлых лет (медиана дня года)."""
    days = sorted(c.day.timetuple().tm_yday for c in champs if c.day.month <= 3)
    doy = days[len(days) // 2] if days else 46
    return date(year, 1, 1) + timedelta(days=doy - 1)


def entered(comp, discipline, sex: str) -> list[int]:
    from apps.entries.models import EntryRow

    return list(EntryRow.entered(comp).filter(event__discipline=discipline, event__sex=sex)
                .values_list("athlete_id", flat=True).distinct())


def probable_field(histories: dict, asof: date, lower: bool, n: int = FIELD_SIZE) -> list[int]:
    """Вероятная заявка, пока настоящей нет: сильнейшие по форме на сегодня (результат за 12 месяцев)."""
    forms = [(a, form(h, asof, lower)) for a, h in histories.items()]
    forms = [(a, f) for a, f in forms if f]
    forms.sort(key=lambda x: x[1].base if lower else -x[1].base)
    return [a for a, _ in forms[:n]]


def _sex_of(athletes) -> dict:
    from apps.athletes.models import Athlete

    return dict(Athlete.objects.filter(pk__in=list(athletes)).values_list("pk", "sex"))


def event_forecast(code: str, sex: str, year: int, today: date) -> dict:
    """Прогноз одного вида: для прошлого года — по настоящим участникам на день чемпионата (сравнение с фактом),
    для будущего — по заявке с портала или вероятной заявке на сегодня."""
    from apps.analytics.services import cached

    return cached("champ_forecast")(_event_forecast)(code, sex, year, today)


def _event_forecast(code: str, sex: str, year: int, today: date) -> dict:
    from apps.athletes.models import Athlete

    from apps.analytics.progress import fmt

    histories, champs, disciplines = load()
    d = disciplines.get(code)
    if d is None:
        return {}
    lower = d.lower_is_better
    hist = histories.get(code, {})
    sexes = _sex_of(hist)
    hist = {a: h for a, h in hist.items() if sexes.get(a) == sex}
    past = next((c for c in champs if c.year == year and c.code == code and c.sex == sex), None)
    comp, mode = None, ""
    if past:
        day, athletes, asof, mode = past.day, list(past.results), past.day, "past"
    else:
        comp = upcoming(year)
        day = comp.start_date if comp else usual_day(champs, year)
        asof = min(today, day)
        athletes = entered(comp, d, sex) if comp else []
        mode = "entries" if athletes else "probable"
        if not athletes:
            athletes = probable_field(hist, asof, lower)
    lead = (day - asof).days
    cells, fails, shocks = train(champs, histories, {c: x.lower_is_better for c, x in disciplines.items()}, year, lead=lead)
    fld = field_of(hist, athletes, asof, lower)
    ents = entrants_for(fld, cells, fails, code, sex)
    sim = simulate(ents, code, lower, SIMS, seed=year, shocks=shocks.get(family_of(code))) if ents else {"rows": [], "summary": {}}
    people = {x.pk: x for x in Athlete.objects.filter(pk__in=[e.athlete for e in ents]).select_related("region")}
    # заявлены, но в этом виде за 12 месяцев не стартовали — шансов не посчитать
    no_form = [x.full_name for x in Athlete.objects.filter(pk__in=set(athletes) - {e.athlete for e in ents})]
    forms = {e.athlete: e for e in ents}
    rows = []
    for r in sim["rows"]:
        e, x = forms[r["athlete"]], people[r["athlete"]]
        rows.append({**r, "name": x.full_name, "region": x.region.name if x.region else "", "birth": x.birth_date.year,
                     "sb": fmt(e.form.sb, d.unit) if e.form.sb is not None else "—", "starts": e.form.starts,
                     "base": fmt(e.form.base, d.unit), "source": e.form.source,
                     "pb": fmt(e.form.pb, d.unit), "mu_s": fmt(r["mu"], d.unit), "lo_s": fmt(r["lo"], d.unit),
                     "hi_s": fmt(r["hi"], d.unit), "sigma_s": _sigma(r["sigma"], d.unit),
                     "fact": None, "place": None, "n": len(e.changes),
                     **{k + "_pct": pct_text(r[k]) for k in ("p1", "p2", "p3", "podium", "pb", "fail")}})
        if past:
            v = past.results.get(r["athlete"])
            rows[-1]["fact"] = fmt(v, d.unit) if v is not None else "без результата"
            rows[-1]["place"] = past.places.get(r["athlete"])
    rows.sort(key=lambda r: (-r["podium"], -r["p1"], r["mu"] if lower else -(r["mu"] or 0)))
    s = sim["summary"]
    summary = {**s, **{k + "_s": fmt(s.get(k), d.unit) for k in ("winner", "third", "third_lo", "third_hi")},
               "sensation_pct": pct_text(s.get("sensation"))}
    if past:
        by_place = {p: a for a, p in past.places.items()}
        summary["fact_winner"] = fmt(past.results[by_place[1]], d.unit) if 1 in by_place else None
        summary["fact_third"] = fmt(past.results[by_place[3]], d.unit) if 3 in by_place else None
        summary["fact_sensation"] = any(forms[a].sb_rank > 3 for p, a in by_place.items() if p <= 3 and a in forms)
    return {"discipline": d, "code": code, "sex": sex, "year": year, "day": day, "asof": asof, "mode": mode, "lead": lead,
            "competition": comp.name if comp else "", "rows": rows, "summary": summary, "no_form": no_form,
            "chart": _chart(rows[:8], d, lower, s.get("third"))}


def pct_text(p: float | None) -> str:
    """Вероятность словами для таблицы: 0 — прочерк, меньше 1% — «<1%»."""
    if not p:
        return "—"
    if p < 0.01:
        return "<1%"
    if p > 0.99 and p < 1:
        return ">99%"
    return f"{round(p * 100)}%"


def _sigma(v, unit: str) -> str:
    if v is None:
        return "—"
    return f"±{v:.2f}" if unit != "points" else f"±{v:.0f}"


def _chart(rows: list[dict], d, lower: bool, third) -> dict:
    """Плотности результатов (до 8 участников с наибольшей вероятностью подиума) и полосы медалей."""
    from apps.analytics.progress import fmt

    vals = sorted(v for r in rows for v in r["sample"])
    if len(vals) < 10:
        return {}
    lo, hi = quantile(vals, 0.01), quantile(vals, 0.99)
    if hi <= lo:
        hi = lo + 0.1
    grid = [lo + (hi - lo) * i / 59 for i in range(60)]
    return {"grid": [round(x, 3) for x in grid], "labels": [fmt(x, d.unit) for x in grid], "lower": lower,
            "unit": d.unit, "third": third,
            "series": [{"name": r["name"], "y": [round(y, 4) for y in density(r["sample"], grid)]} for r in rows],
            "medals": [{"name": r["name"], "p1": round(r["p1"] * 100, 1), "p2": round(r["p2"] * 100, 1),
                        "p3": round(r["p3"] * 100, 1)} for r in rows]}


def accuracy(year: int) -> dict:
    from apps.analytics.services import cached

    return cached("champ_forecast_acc")(_accuracy)(year)


def _accuracy(year: int) -> dict:
    """Проверка на 8 последних чемпионатах до year."""
    histories, champs, disciplines = load()
    years = sorted({c.year for c in champs if c.year < year})[-8:]
    out = backtest(champs, histories, {c: x.lower_is_better for c, x in disciplines.items()}, years)
    if out:
        out["checked_years"] = years
    return out


def events() -> list:
    from apps.competitions.models import Discipline

    order = {c: i for i, c in enumerate(EVENTS)}
    return sorted(Discipline.objects.filter(code__in=EVENTS), key=lambda d: order[d.code])

# ---- проверка ----
today = timezone.localdate()
t = time.time()
hist, champs, disc = load()
print("загрузка", round(time.time() - t, 1), "с; чемпионатов:", len(champs))
lower_of = {c: x.lower_is_better for c, x in disc.items()}
years = sorted({c.year for c in champs})[-8:]
print("годы проверки", years)
for lead in (0, 14, 70):
    acc = backtest(champs, hist, lower_of, years, lead=lead)
    print(f"\nЗА {lead} ДН.:", {k: v for k, v in acc.items() if k not in ("years", "calibration")})
    print(" калибровка", [(b["bucket"], b["n"], b["p"], b["fact"]) for b in acc["calibration"]])

by_year = {}
for c in champs:
    by_year.setdefault(c.year, []).append(len(c.results))
print("\nЧЕМПИОНАТЫ ПО ГОДАМ (видов×пол, участников):", {y: (len(v), sum(v)) for y, v in sorted(by_year.items())})

for code in ("run-60", "long-jump"):
    for sex in ("M", "F"):
        t = time.time()
        d = _event_forecast(code, sex, target_year({c.year for c in champs}, today), today)
        print(f"\n{code} {sex} ({d['mode']}, за {d['lead']} дн., {round(time.time() - t, 1)} с):", {k: d["summary"].get(k + "_s") for k in ("winner", "third", "third_lo", "third_hi")}, "сенсация", d["summary"].get("sensation_pct"))
        for r in d["rows"][:6]:
            print(" ", r["name"], r["base"], r["source"], r["mu_s"], r["lo_s"], r["hi_s"], r["p1_pct"], r["podium_pct"], "ЛР", r["pb_pct"], "n", r["n"])
