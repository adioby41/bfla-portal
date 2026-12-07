"""Подраздел аналитики «Прогресс и отбор» (план аналитики результатов, 07.12.2026).

То, чего нет на остальных вкладках: готовность данных, возрастные кривые и возраст пика, отбор в резерв по кривой
ровесников, относительный возраст, ранние сигналы, рейтинг тренеров/учреждений/областей и карточка цели спортсмена.

Общие правила те же, что у всей аналитики: лучший результат сезона по виду и снаряду, без ручного времени и
попутного ветра больше +2,0; результаты с детским снарядом или юношескими барьерами сравниваются только между собой.
Возраст в сезоне — год сезона минус год рождения."""

from __future__ import annotations

import math
import re
import statistics
from collections import Counter, defaultdict
from datetime import date, timedelta
from decimal import Decimal

from django.db.models import Count, Max, Q

from apps.athletes.models import Athlete, Coach, NotSameAthlete, ProtocolResult, is_hand_timed
from apps.competitions.models import Discipline
from apps.scoring.services import ranks

from .services import FIRST_FULL_SEASON, GROUP_LABELS, _all_bests, cached, group_of, improvement, ranked, top_athletes

PEER_SHARE = 0.2          # «лучшие 20% своего года рождения»
MIN_PEERS = 5             # меньше ровесников — проценты ничего не значат
YOUTH = (12, 19)          # отбор в резерв: 12–19 лет в сезоне (U20 и младше)
RESERVE = (14, 23)        # резерв для ранних сигналов
CURVE_AGES = (10, 40)
NO_STARTS_DAYS = 183      # «не стартовал 6+ месяцев»
DECLINE = {"field": 5.0, "track": 3.0}     # «резко ухудшился»: на столько процентов хуже прошлого сезона
FIELD_GROUPS = ("jump_h", "jump_v", "throw", "combined")
WIND_CODES = ("run-100", "run-200", "hurdles-100", "hurdles-110", "long-jump", "triple-jump")
HEATS_CODES = ("run-60", "run-100", "run-200", "run-400", "hurdles-60", "hurdles-100", "hurdles-110")


def fmt(value, unit: str) -> str:
    """Значение обратно в вид протокола: 10.52, 1:52.30, 2:11:05.00, 7.45, 7845."""
    if value is None:
        return "—"
    v = float(value)
    if unit == "time":
        if v >= 3600:
            return f"{int(v // 3600)}:{int(v % 3600 // 60):02d}:{v % 60:05.2f}"
        return f"{int(v // 60)}:{v % 60:05.2f}" if v >= 60 else f"{v:.2f}"
    if unit == "points":
        return f"{v:.0f}"
    return f"{v:.2f}"


def pct_change(old, new, lower: bool) -> float:
    """Прирост в процентах (плюс — лучше) от old к new."""
    old, new = float(old), float(new)
    return (old - new) / old * 100 if lower else (new - old) / old * 100


def improve(value, pct: float, lower: bool) -> Decimal:
    """Результат, улучшенный на pct процентов."""
    v = float(value)
    return Decimal(str(round(v * (1 - pct / 100) if lower else v * (1 + pct / 100), 3)))


def better(lower: bool, a, b) -> bool:
    return a < b if lower else a > b


def place_in(values: list, value, lower: bool) -> int:
    """Место значения среди values (1 — лучший), равные делят место."""
    return 1 + sum(1 for v in values if better(lower, v, value))


def top_cut(n: int, share: float = PEER_SHARE) -> int:
    """Сколько мест из n входят в «лучшие share» (хотя бы одно)."""
    return max(1, math.ceil(n * share))


def quantile_best(values: list, share: float, lower: bool):
    """Граница «лучших share»: результат на месте ceil(n·share) от лучшего."""
    ordered = sorted(values, reverse=not lower)
    return ordered[top_cut(len(ordered), share) - 1]


def _bests(discipline: Discipline, sex: str, seasons=None, athlete_ids=None) -> tuple[dict, dict]:
    """Лучшие результаты сезона в одном виде: {(спортсмен, снаряд, сезон): [значение, результат, стартов]} и даты рождения."""
    qs = (ProtocolResult.objects.filter(discipline=discipline, athlete__sex=sex).exclude(value=None).exclude(wind__gt=2)
          .exclude(athlete__status=Athlete.Status.GUEST))
    if seasons:
        qs = qs.filter(date__year__in=list(seasons))
    if athlete_ids is not None:
        qs = qs.filter(athlete_id__in=list(athlete_ids))
    lower = discipline.lower_is_better
    best, births, hand = {}, {}, {}
    for a, impl, day, value, result, birth in qs.values_list("athlete_id", "implement", "date", "value", "result",
                                                             "athlete__birth_date").iterator(chunk_size=10000):
        h = hand.get(result)
        if h is None:
            h = hand[result] = is_hand_timed(discipline, result)
        if h:
            continue
        births[a] = birth
        k = (a, impl, day.year)
        cur = best.get(k)
        if cur is None:
            best[k] = [value, result, 1]
        else:
            cur[2] += 1
            if better(lower, value, cur[0]):
                cur[0], cur[1] = value, result
    return best, births


def implements(discipline: Discipline, sex: str) -> list[tuple[str, int]]:
    """Снаряды/барьеры, с которыми есть результаты в виде: [(снаряд, результатов)], взрослый первым."""
    rows = (ProtocolResult.objects.filter(discipline=discipline, athlete__sex=sex).exclude(value=None)
            .values_list("implement").annotate(n=Count("id")).order_by("-n"))
    out = sorted(rows, key=lambda r: (r[0] != "", -r[1]))
    return out or [("", 0)]


# --- Готовность данных (этап 1 плана) --------------------------------------------------------------------------------

def _norm_name(name: str) -> str:
    return re.sub(r"[\s.,\-–()]", "", name.casefold()).replace("ё", "е")


def duplicate_candidates(limit: int = 100) -> dict:
    """Возможные дубли: одна фамилия, первая буква имени, пол и год рождения — у тех, у кого есть результаты.
    Пары, которые администратор уже отметил «разные люди», не показываются."""
    with_results = set(ProtocolResult.objects.values_list("athlete_id", flat=True).distinct())
    groups = defaultdict(list)
    for a in (Athlete.objects.filter(pk__in=with_results).exclude(status=Athlete.Status.GUEST)
              .select_related("region").only("pk", "last_name", "first_name", "middle_name", "sex", "birth_date",
                                             "region__name")):
        first = a.first_name.strip().casefold()[:1]
        groups[(a.last_name.strip().casefold().replace("ё", "е"), first, a.sex, a.birth_date.year)].append(a)
    not_same = {frozenset(p) for p in NotSameAthlete.objects.values_list("first_id", "second_id")}
    found = []
    for people in groups.values():
        if len(people) < 2:
            continue
        pairs = [(x.pk, y.pk) for i, x in enumerate(people) for y in people[i + 1:]]
        if all(frozenset(p) in not_same for p in pairs):
            continue
        found.append(people)
    found.sort(key=lambda g: (g[0].last_name, g[0].first_name))
    return {"total": len(found), "groups": found[:limit]}


@cached("pg_data")
def data_readiness() -> dict:
    """Ответы на «Проверить на портале» из плана: глубина истории, даты рождения, дубли, поля, тренеры."""
    by_year = list(ProtocolResult.objects.values_list("date__year").annotate(n=Count("id"), a=Count("athlete", distinct=True))
                   .order_by("date__year"))
    full = [y for y, n, _ in by_year if y >= FIRST_FULL_SEASON]
    athletes = Athlete.objects.filter(pk__in=ProtocolResult.objects.values("athlete_id")).exclude(status=Athlete.Status.GUEST)
    n_athletes = athletes.count()
    jan1 = athletes.filter(birth_date__month=1, birth_date__day=1).count()

    res = ProtocolResult.objects.all()
    total = res.count()

    def share(part, whole):
        return {"n": part, "total": whole, "pct": round(part / whole * 100, 1) if whole else None}

    wind = res.filter(discipline__code__in=WIND_CODES, date__month__gte=4, date__month__lte=10).exclude(value=None)
    heats = res.filter(discipline__code__in=HEATS_CODES)
    hand = sum(1 for d, r in res.filter(discipline__group__in=("run", "hurdles"), discipline__distance_m__lte=600)
               .exclude(value=None).values_list("discipline_id", "result").iterator(chunk_size=20000)
               if re.fullmatch(r"(?:\d+:)?\d{1,2}[.,]\d", (r or "").strip()))
    sprint_total = res.filter(discipline__group__in=("run", "hurdles"), discipline__distance_m__lte=600).exclude(value=None).count()
    throws = res.filter(discipline__group="throw").exclude(value=None)
    statuses = Counter()
    for r in res.filter(value=None).values_list("result", flat=True).iterator(chunk_size=20000):
        key = (r or "").strip().upper().replace(".", "")
        statuses[key if key in ("DNF", "DNS", "DQ", "NM") else "другое"] += 1
    fields = [
        ("Ветер у спринта и горизонтальных прыжков (стадион, апрель–октябрь)", share(wind.exclude(wind=None).count(), wind.count())),
        ("Раунд у бега до 400 м и барьеров", share(heats.exclude(round="").count(), heats.count())),
        ("Место в протоколе", share(res.exclude(place=None).count(), total)),
        ("Соревнование в справочнике: уровень и зал/стадион", share(res.exclude(archive_competition=None).count(), total)),
        ("Метания с пометкой детского снаряда", share(throws.exclude(implement="").count(), throws.count())),
        ("Ручной хронометраж в беге до 600 м (в аналитику не идёт)", share(hand, sprint_total)),
    ]
    active_ids = set(ProtocolResult.objects.filter(date__gte=date.today() - timedelta(days=730))
                     .values_list("athlete_id", flat=True).distinct())
    with_coach = set(Coach.athletes.through.objects.filter(athlete_id__in=list(active_ids)).values_list("athlete_id", flat=True))
    with_current = set(Coach.current_athletes.through.objects.filter(athlete_id__in=list(active_ids))
                       .values_list("athlete_id", flat=True))
    with_school = set(Athlete.objects.filter(pk__in=list(active_ids)).exclude(school=None).values_list("pk", flat=True))
    people = [
        ("Действующие спортсмены (старты за 2 года) с тренером", share(len(with_coach & active_ids), len(active_ids))),
        ("…из них с отметкой «действующий тренер»", share(len(with_current & active_ids), len(active_ids))),
        ("Действующие спортсмены с учреждением (СУСУ, клуб)", share(len(with_school & active_ids), len(active_ids))),
    ]
    names = defaultdict(list)
    for d in Discipline.objects.filter(pk__in=ProtocolResult.objects.values("discipline_id")).order_by("sort_order"):
        names[(_norm_name(d.name), d.short_track)].append(d)
    clashes = [ds for ds in names.values() if len(ds) > 1]
    dups = duplicate_candidates()
    checks = [
        ("С какого года есть результаты", (f"с {by_year[0][0]} года" + (f", полноценно — с {FIRST_FULL_SEASON}"
         if by_year[0][0] < FIRST_FULL_SEASON else "") + f": {len(full)} полных сезонов (для кривых нужно от 5)")
         if by_year else "результатов нет", len(full) >= 5),
        ("У всех спортсменов есть дата рождения и уникальный ID", "да: дата рождения обязательна, у каждой карточки свой номер; "
         f"у {jan1} из {n_athletes} дата 01.01 — часто это значит, что известен только год", True),
        ("Сколько дублей карточек", f"{dups['total']} групп похожих карточек (фамилия, имя на ту же букву, год рождения)",
         dups["total"] == 0),
        ("Хранятся ли ветер, хронометраж, раунд, вес снаряда", "да, все четыре поля; заполненность — в таблице ниже", True),
        ("Как тренер привязан к спортсмену, есть ли история смены", "тренеры и отметка «действующий», но без дат — "
         "истории по периодам нет, прирост считается по текущим ученикам", False),
        ("Можно ли выгрузить всё одной таблицей", "да: CSV ниже, только для администраторов федерации", True),
    ]
    return {"by_year": [{"year": y, "results": n, "athletes": a} for y, n, a in by_year], "checks": checks,
            "fields": fields, "people": people, "statuses": sorted(statuses.items(), key=lambda x: -x[1]),
            "athletes": n_athletes, "jan1": jan1, "results": total,
            "clashes": clashes, "dups": dups}


# --- Возрастные кривые и возраст пика --------------------------------------------------------------------------------

@cached("pg_curve")
def curves(discipline_id: int, sex: str, implement: str = "", last_season: int | None = None) -> dict:
    """Кривая страны: по возрасту — сколько спортсменов, медиана и граница лучших 10% лучших результатов сезона.
    Типичный прирост: медиана изменения от прошлого сезона к этому у тех, кто выступал оба сезона.
    Возраст пика: в каком возрасте показан лучший результат карьеры у тех, кто уже закончил (нет стартов 2 сезона)
    и выступал в виде хотя бы 3 сезона."""
    d = Discipline.objects.get(pk=discipline_id)
    lower = d.lower_is_better
    best, births = _bests(d, sex)
    last_season = last_season or max((k[2] for k in best), default=date.today().year)
    by_age, growth = defaultdict(list), defaultdict(list)
    career = defaultdict(dict)                       # спортсмен -> {сезон: значение}
    for (a, impl, y), (value, _, _) in best.items():
        if impl != implement:
            continue
        age = y - births[a].year
        if CURVE_AGES[0] <= age <= CURVE_AGES[1]:
            by_age[age].append(value)
        career[a][y] = value
    for a, seasons in career.items():
        for y, value in seasons.items():
            prev = seasons.get(y - 1)
            if prev:
                growth[y - births[a].year].append(pct_change(prev, value, lower))
    rows = []
    for age in sorted(by_age):
        vals = by_age[age]
        if len(vals) < MIN_PEERS:
            continue
        g = growth.get(age, [])
        rows.append({"age": age, "n": len(vals), "median": statistics.median(vals), "top10": quantile_best(vals, 0.1, lower),
                     "best": min(vals) if lower else max(vals),
                     "growth": round(statistics.median(g), 1) if len(g) >= MIN_PEERS else None, "growth_n": len(g)})
    for r in rows:
        for k in ("median", "top10", "best"):
            r[k + "_text"] = fmt(r[k], d.unit)
    peaks, elite_peaks, careers = [], [], []
    for a, seasons in career.items():
        if len(seasons) < 3 or max(seasons) > last_season - 2:
            continue
        top_y = sorted(seasons, key=lambda y: (seasons[y] if lower else -seasons[y], y))[0]
        careers.append((seasons[top_y], top_y - births[a].year))
    if careers:
        peaks = [age for _, age in careers]
        edge = quantile_best([v for v, _ in careers], 0.1, lower)
        elite_peaks = [age for v, age in careers if not better(lower, edge, v)]
    peak = {"n": len(peaks), "median": statistics.median(peaks) if peaks else None,
            "elite_n": len(elite_peaks), "elite_median": statistics.median(elite_peaks) if elite_peaks else None,
            "hist": sorted(Counter(peaks).items())}
    return {"rows": rows, "peak": peak, "unit": d.unit, "lower": lower,
            "growth": {r["age"]: r["growth"] for r in rows if r["growth"] is not None}}


def athlete_curve(athlete: Athlete, discipline: Discipline, implement: str = "") -> list[dict]:
    """Лучшие результаты спортсмена по сезонам в виде (для наложения на кривую)."""
    best, births = _bests(discipline, athlete.sex, athlete_ids=[athlete.pk])
    return sorted(({"age": y - athlete.birth_date.year, "season": y, "value": float(v), "result": r}
                   for (a, impl, y), (v, r, _) in best.items() if impl == implement), key=lambda x: x["season"])


# --- Отбор в резерв по кривой ----------------------------------------------------------------------------------------

def _youth_cohorts(season: int, discipline: Discipline, sex: str, implement: str):
    best, births = _bests(discipline, sex, seasons=(season - 1, season))
    now = {a: v for (a, impl, y), v in best.items() if y == season and impl == implement}
    prev = {a: v for (a, impl, y), v in best.items() if y == season - 1 and impl == implement}
    cohorts = defaultdict(list)                      # год рождения -> значения сезона
    for a, v in now.items():
        cohorts[births[a].year].append(v[0])
    return now, prev, births, cohorts


@cached("pg_peers")
def peers(season: int, discipline_id: int, sex: str, implement: str = "", only_candidates: bool = True) -> dict:
    """Кандидаты в резерв (12–19 лет): результат входит в лучшие 20% своего года рождения ИЛИ прирост к прошлому сезону
    выше типичного для этого возраста (медиана по стране за все годы)."""
    d = Discipline.objects.get(pk=discipline_id)
    lower = d.lower_is_better
    norms = curves(discipline_id, sex, implement)["growth"]
    now, prev, births, cohorts = _youth_cohorts(season, d, sex, implement)
    rows = []
    for a, (value, result, n) in now.items():
        born = births[a].year
        age = season - born
        if not YOUTH[0] <= age <= YOUTH[1]:
            continue
        cohort = cohorts[born]
        place = place_in(cohort, value, lower)
        in_top = len(cohort) >= MIN_PEERS and place <= top_cut(len(cohort))
        growth = typical = None
        if a in prev:
            growth = round(pct_change(prev[a][0], value, lower), 1)
        typical = norms.get(age)
        fast = growth is not None and typical is not None and growth > max(typical, 0)
        if only_candidates and not (in_top or fast):
            continue
        rows.append({"athlete_id": a, "born": born, "age": age, "result": result, "value": value, "starts": n,
                     "place": place, "cohort": len(cohort), "top_pct": round(place / len(cohort) * 100),
                     "in_top": in_top, "prev": prev[a][1] if a in prev else "", "growth": growth, "typical": typical,
                     "fast": fast, "both": in_top and fast})
    people = Athlete.objects.select_related("region", "school").in_bulk([r["athlete_id"] for r in rows])
    for r in rows:
        r["athlete"] = people[r["athlete_id"]]
    rows.sort(key=lambda r: (-r["born"], r["place"]))
    return {"rows": rows, "total": sum(1 for a in now if YOUTH[0] <= season - births[a].year <= YOUTH[1]),
            "top": sum(r["in_top"] for r in rows), "fast": sum(r["fast"] and not r["in_top"] for r in rows),
            "both": sum(r["both"] for r in rows)}


# --- Относительный возраст -------------------------------------------------------------------------------------------

def strong_youth(season: int) -> tuple[set, set, dict]:
    """Все юные (12–19 лет) с результатами сезона и те, кто в лучших 20% своего года рождения хотя бы в одном виде."""
    groups = defaultdict(list)
    for b in _all_bests(season):
        age = season - b.athlete.birth_date.year
        if YOUTH[0] <= age <= YOUTH[1] and b.discipline.group != "relay":
            groups[(b.discipline.pk, b.implement, b.athlete.sex, b.athlete.birth_date.year)].append(b)
    everyone, strong, people = set(), set(), {}
    for items in groups.values():
        for b in items:
            everyone.add(b.athlete.pk)
            people[b.athlete.pk] = b.athlete
        if len(items) >= MIN_PEERS:
            strong.update(b.athlete.pk for b in ranked(items)[:top_cut(len(items))])
    return everyone, strong, people


@cached("pg_rae")
def relative_age(season: int) -> dict:
    """Кварталы рождения: все юные спортсмены сезона и лучшие 20% своего года рождения. Даты 01.01 не считаются —
    у старых протоколов это обычно «известен только год»."""
    everyone, strong, people = strong_youth(season)
    jan1 = {a for a in everyone if (people[a].birth_date.month, people[a].birth_date.day) == (1, 1)}
    out = []
    for sex in ("", "M", "F"):
        pool = [a for a in everyone - jan1 if not sex or people[a].sex == sex]
        top = [a for a in pool if a in strong]
        q_all = Counter((people[a].birth_date.month - 1) // 3 for a in pool)
        q_top = Counter((people[a].birth_date.month - 1) // 3 for a in top)
        quarters = []
        for q in range(4):
            pa = q_all[q] / len(pool) * 100 if pool else 0
            pt = q_top[q] / len(top) * 100 if top else 0
            quarters.append({"q": ["I (янв–мар)", "II (апр–июн)", "III (июл–сен)", "IV (окт–дек)"][q], "all": q_all[q],
                             "all_pct": round(pa, 1), "top": q_top[q], "top_pct": round(pt, 1),
                             "ratio": round(pt / pa, 2) if pa else None})
        first, last = quarters[0]["top_pct"], quarters[3]["top_pct"]
        out.append({"sex": sex, "label": {"": "Все", "M": "Юноши", "F": "Девушки"}[sex], "n": len(pool), "top_n": len(top),
                    "quarters": quarters, "skew": round(first / last, 2) if last else None})
    return {"rows": out, "jan1": len(jan1), "total": len(everyone)}


# --- Ранние сигналы --------------------------------------------------------------------------------------------------

@cached("pg_signals")
def signals(season: int, today: date | None = None) -> dict:
    """Резерв — спортсмены 14–23 лет, которые в этом или прошлом сезоне были в лучших 20% своего года рождения хотя бы
    в одном виде. Сигналы: нет стартов 6+ месяцев; два сезона без улучшения личного рекорда в основном виде;
    резкое ухудшение лучшего результата сезона (бег и ходьба — на 3%, техника — на 5%, минимум 2 старта)."""
    today = today or date.today()
    reserve, people = set(), {}
    for y in (season - 1, season):
        _, strong, ppl = strong_youth(y)
        for a in strong:
            if RESERVE[0] <= season - ppl[a].birth_date.year <= RESERVE[1]:
                reserve.add(a)
                people[a] = ppl[a]
    last = dict(ProtocolResult.objects.filter(athlete_id__in=list(reserve)).values_list("athlete_id")
                .annotate(m=Max("date")))
    disciplines = {d.pk: d for d in Discipline.objects.all()}
    hist = defaultdict(lambda: defaultdict(list))    # спортсмен -> (вид, снаряд) -> [(сезон, значение)]
    for a, d_id, impl, day, value, result in (ProtocolResult.objects.filter(athlete_id__in=list(reserve))
                                              .exclude(value=None).exclude(wind__gt=2)
                                              .values_list("athlete_id", "discipline_id", "implement", "date", "value", "result")
                                              .iterator(chunk_size=10000)):
        d = disciplines[d_id]
        if d.group == "relay" or is_hand_timed(d, result):
            continue
        hist[a][(d_id, impl)].append((day.year, value))
    rows = []
    for a in reserve:
        flags = []
        gone = (today - last[a]).days if a in last else None
        if gone is not None and gone >= NO_STARTS_DAYS:
            flags.append(("gone", f"нет стартов {gone // 30} мес. (последний {last[a]:%d.%m.%Y})"))
        series = hist.get(a, {})
        recent = {k: sum(1 for y, _ in v if y >= season - 1) for k, v in series.items()}
        main = max(recent, key=lambda k: (recent[k], len(series[k])), default=None)
        if main and recent[main]:
            d = disciplines[main[0]]
            lower = d.lower_is_better
            sb = defaultdict(list)
            for y, v in series[main]:
                sb[y].append(v)
            best_of = {y: (min(v) if lower else max(v)) for y, v in sb.items()}
            before = [v for y, v in best_of.items() if y < season - 1]
            if season in best_of and season - 1 in best_of and before:
                pb_before = min(before) if lower else max(before)
                if not better(lower, best_of[season], pb_before) and not better(lower, best_of[season - 1], pb_before):
                    flags.append(("flat", f"{d.name}: два сезона без нового ЛР ({fmt(pb_before, d.unit)})"))
            if season in best_of and season - 1 in best_of and len(sb[season]) >= 2:
                drop = -pct_change(best_of[season - 1], best_of[season], lower)
                limit = DECLINE["field" if d.group in FIELD_GROUPS else "track"]
                if drop >= limit:
                    flags.append(("drop", f"{d.name}: {fmt(best_of[season - 1], d.unit)} → {fmt(best_of[season], d.unit)} "
                                          f"(хуже на {drop:.1f}%)"))
        if flags:
            rows.append({"athlete": people[a], "age": season - people[a].birth_date.year, "flags": flags,
                         "kinds": {k for k, _ in flags}})
    order = {"gone": 0, "drop": 1, "flat": 2}
    rows.sort(key=lambda r: (min(order[k] for k in r["kinds"]), r["athlete"].last_name))
    return {"rows": rows, "reserve": len(reserve), "today": today,
            "counts": {k: sum(k in r["kinds"] for r in rows) for k in order}}


# --- Тренеры, учреждения, области ------------------------------------------------------------------------------------

ORG_SORTS = {"top": "В топ-10 по возрасту", "growth": "Прирост", "ret18": "Удержание после 18", "ret20": "Удержание после 20",
             "intl": "Международные старты", "active": "Активных"}


def _retention() -> tuple[dict, int]:
    """Сезоны по возрастам: {спортсмен: множество возрастов}, последний сезон."""
    from .models import AthleteSeason

    ages = defaultdict(set)
    last = 0
    for a, age, y in AthleteSeason.objects.values_list("athlete_id", "age", "season").iterator(chunk_size=20000):
        ages[a].add(age)
        last = max(last, y)
    return ages, last


@cached("pg_orgs")
def organizations(season: int, by: str = "region", sort: str = "top") -> list[dict]:
    """Рейтинг по плану: активные, сколько в топ-10 своей возрастной группы, средний прирост, удержание после 18 и 20 лет,
    международные старты, охват видов. Принадлежность — текущая (история смены тренера и учреждения не хранится)."""
    rows = _all_bests(season)
    active = {b.athlete.pk: b.athlete for b in rows}
    top10 = top_athletes(rows, 10)
    growth = improvement(season)
    disciplines = defaultdict(set)
    for b in rows:
        disciplines[b.athlete.pk].add(b.discipline.code.removesuffix("-sh"))
    intl = set(ProtocolResult.objects.filter(date__year=season).filter(Q(archive_competition__level="intl") |
                                                                      Q(source__in=["WA", "EA"]))
               .values_list("athlete_id", flat=True).distinct())
    ages, last = _retention()
    members, names = defaultdict(set), {}
    everyone = Athlete.objects.exclude(status=Athlete.Status.GUEST)
    if by == "coach":
        current = defaultdict(set)
        for a, c in Coach.current_athletes.through.objects.values_list("athlete_id", "coach_id"):
            current[a].add(c)
        for a, c in Coach.athletes.through.objects.values_list("athlete_id", "coach_id"):
            if not current.get(a) or c in current[a]:
                members[c].add(a)
        names = {c.pk: str(c) for c in Coach.objects.filter(pk__in=list(members))}
    elif by == "school":
        from apps.athletes.models import SportsSchool

        for a, s in everyone.exclude(school=None).values_list("pk", "school_id"):
            members[s].add(a)
        names = {s.pk: str(s) for s in SportsSchool.objects.filter(pk__in=list(members))}
    else:
        from apps.accounts.models import Region

        for a, r in everyone.values_list("pk", "region_id"):
            members[r].add(a)
        names = {r.pk: r.name for r in Region.objects.filter(pk__in=list(members))}
    births = dict(everyone.values_list("pk", "birth_date__year"))

    def retained(ids, base_ages, older, need):
        base = [a for a in ids if ages.get(a, set()) & base_ages and births.get(a) and last - births[a] >= need]
        kept = [a for a in base if any(x >= older for x in ages[a])]
        return (round(len(kept) / len(base) * 100) if base else None), len(base)

    out = []
    for key, ids in members.items():
        act = ids & active.keys()
        if not act or (by != "region" and len(act) < 3):
            continue
        g = [growth[a] for a in act if a in growth]
        r18, n18 = retained(ids, {17, 18}, 19, 20)
        r20, n20 = retained(ids, {19, 20}, 21, 22)
        out.append({"pk": key, "name": names.get(key, "—"), "active": len(act), "top": len(act & top10),
                    "growth": round(statistics.mean(g), 1) if g else None, "growth_n": len(g),
                    "ret18": r18, "ret18_n": n18, "ret20": r20, "ret20_n": n20, "intl": len(act & intl),
                    "coverage": len(set().union(*(disciplines[a] for a in act)))})
    key = sort if sort in ORG_SORTS else "top"
    out.sort(key=lambda r: (-(r[key] if r[key] is not None else -999), -r["active"]))
    return out[:150]


# --- Цель спортсмена -------------------------------------------------------------------------------------------------

RANK_GOALS = ["МСМК", "МС", "КМС", "1"]


def athlete_goals(athlete: Athlete, season: int, today: date | None = None) -> list[dict]:
    """По каждому виду последних двух сезонов: лучший сезона и ЛР, форма (среднее 3 лучших за 12 месяцев), место среди
    ровесников того же года рождения, типичный прирост в этом возрасте и реалистичная цель на следующий сезон,
    разрыв до разрядов и нормативов отбора."""
    from .models import QualifyingStandard

    today = today or date.today()
    qs = (athlete.protocol_results.exclude(value=None).exclude(wind__gt=2).select_related("discipline")
          .order_by("date"))
    series = defaultdict(list)
    for r in qs:
        if r.discipline.group == "relay" or is_hand_timed(r.discipline, r.result):
            continue
        series[(r.discipline, r.implement)].append(r)
    out = []
    for (d, impl), results in sorted(series.items(), key=lambda x: x[0][0].sort_order):
        if not any(r.date.year >= season - 1 for r in results):
            continue
        lower = d.lower_is_better
        pick = (lambda rs: min(rs, key=lambda r: r.value)) if lower else (lambda rs: max(rs, key=lambda r: r.value))
        this = [r for r in results if r.date.year == season]
        sb = pick(this) if this else None
        pb = pick(results)
        recent = sorted((r.value for r in results if r.date >= today - timedelta(days=365)), reverse=not lower)[:3]
        form = sum(recent) / len(recent) if recent else None
        age = season - athlete.birth_date.year
        row = {"discipline": d, "implement": impl, "sb": sb, "pb": pb, "form": fmt(form, d.unit) if form else "—",
               "form_n": len(recent), "age": age, "place": None, "cohort": 0, "typical": None, "target": None, "gaps": []}
        if sb:
            _, _, births, cohorts = _youth_cohorts(season, d, athlete.sex, impl)
            cohort = cohorts.get(athlete.birth_date.year, [])
            if len(cohort) >= 2:
                row["place"], row["cohort"] = place_in(cohort, sb.value, lower), len(cohort)
                row["top_pct"] = round(row["place"] / len(cohort) * 100)
            typical = curves(d.pk, athlete.sex, impl)["growth"].get(age + 1)
            row["typical"] = typical
            if typical is not None:
                row["target"] = fmt(improve(sb.value, max(typical, 0), lower), d.unit)
        base = sb or pb
        key = ranks.event_key(d.code.removesuffix("-sh"), d.group, d.distance_m, d.short_track)
        group = group_of(athlete.birth_date, season)
        if key and not impl:
            for rank, limit in ranks.thresholds(key, athlete.sex, group) or []:
                if rank in RANK_GOALS:
                    row["gaps"].append(_gap(rank, Decimal(str(limit)), base.value, d))
        for st in (QualifyingStandard.objects.filter(discipline=d, sex=athlete.sex, season__gte=season)
                   .exclude(value=None).order_by("season", "name")):
            if st.group == "SEN" or st.group == group_of(athlete.birth_date, st.season):
                row["gaps"].append(_gap(st.name, st.value, base.value, d))
        out.append(row)
    return out


def _gap(label: str, limit: Decimal, value: Decimal, d: Discipline) -> dict:
    lower = d.lower_is_better
    done = (value <= limit) if lower else (value >= limit)
    diff = abs(value - limit)
    pct = float(diff / limit * 100)
    return {"label": label, "limit": fmt(limit, d.unit), "done": done,
            "gap": fmt(diff, d.unit), "pct": round(pct, 1)}


__all__ = ["GROUP_LABELS", "ORG_SORTS", "athlete_curve", "athlete_goals", "curves", "data_readiness", "duplicate_candidates",
           "fmt", "implements", "organizations", "peers", "relative_age", "signals"]


# --- Сборная (составы национальной и сборной команд по годам) --------------------------------------------------------

SQUADS = ["НК основной", "НК переменный", "Стажёрский постоянный", "Стажёрский переменный", "Резервный постоянный",
          "Резервный переменный"]
LEVEL = {"НК": 0, "Стажёрский": 1, "Резервный": 2}


def short_squad(section: str) -> str:
    """Полное название из приказа («Сборная команда - стажерский состав (постоянный)») → короткое («Стажёрский постоянный»)."""
    s = section.lower().replace("ё", "е")
    kind = "постоянный" if "постоян" in s else "переменный" if "перемен" in s else "основной" if "основн" in s else ""
    for key, name in (("стажер", "Стажёрский"), ("резерв", "Резервный"), ("национальн", "НК")):
        if key in s:
            return f"{name} {kind}".strip()
    return section


def squad_level(section: str) -> int:
    """0 — национальная команда, 1 — стажёрский, 2 — резервный состав (другое — 3)."""
    return next((v for k, v in LEVEL.items() if section.startswith(k)), 3)


def squads() -> dict:
    """{спортсмен: {год: состав}} из составов НК."""
    from apps.athletes.models import NationalTeamEntry

    out = defaultdict(dict)
    for a, y, sec in NationalTeamEntry.objects.values_list("athlete_id", "year", "section"):
        out[a][y] = short_squad(sec)
    return out


def team_of(year: int) -> dict:
    """{спортсмен: состав} в году."""
    return {a: ys[year] for a, ys in squads().items() if year in ys}


@cached("pg_team")
def national_team(year: int, by: str = "region") -> dict:
    """Составы по годам; путь резерв → стажёрский → НК; возраст входа в НК; приход и выбытие; вклад областей,
    учреждений и тренеров (текущих по карточке); сигналы по составу этого года."""
    team = squads()
    if not team:
        return {"empty": True}
    years = sorted({y for ys in team.values() for y in ys})
    births = dict(Athlete.objects.filter(pk__in=list(team)).values_list("pk", "birth_date"))
    counts = {s: [sum(1 for ys in team.values() if ys.get(y) == s) for y in years] for s in SQUADS}
    flow = []
    for y in years[1:]:
        now = {a for a, ys in team.items() if y in ys}
        before = {a for a, ys in team.items() if y - 1 in ys}
        up = sum(1 for a in now & before if squad_level(team[a][y]) < squad_level(team[a][y - 1]))
        down = sum(1 for a in now & before if squad_level(team[a][y]) > squad_level(team[a][y - 1]))
        flow.append({"year": y, "new": len(now - before), "left": len(before - now), "up": up, "down": down})
    # путь из резерва: первые годы в списках — резервный состав, первый год не первый в данных (иначе не видно начала)
    start = [a for a, ys in team.items() if min(ys) > years[0] and squad_level(ys[min(ys)]) == 2]
    reached = {lvl: sum(1 for a in start if any(squad_level(s) <= lvl for s in team[a].values())) for lvl in (1, 0)}
    into_nk = []
    for a, ys in team.items():
        nk = [y for y, s in ys.items() if squad_level(s) == 0]
        if nk and min(ys) > years[0] and a in births:
            into_nk.append(min(nk) - births[a].year)
    pipe = {"start": len(start), "staj": reached[1], "nk": reached[0],
            "staj_pct": round(reached[1] / len(start) * 100) if start else None,
            "nk_pct": round(reached[0] / len(start) * 100) if start else None,
            "nk_age": statistics.median(into_nk) if into_nk else None, "nk_age_n": len(into_nk),
            "nk_age_hist": sorted(Counter(into_nk).items())}
    ages = {}
    if year in years:
        for s in SQUADS:
            vals = [year - births[a].year for a, ys in team.items() if ys.get(year) == s and a in births]
            ages[s] = statistics.median(vals) if vals else None
    # вклад: сколько в составах года, из них в НК, и новых в НК за год
    members, names = defaultdict(set), {}
    ids = [a for a, ys in team.items() if year in ys]
    if by == "coach":
        for a, c in Coach.athletes.through.objects.filter(athlete_id__in=ids).values_list("athlete_id", "coach_id"):
            members[c].add(a)
        names = {c.pk: str(c) for c in Coach.objects.filter(pk__in=list(members))}
    elif by == "school":
        from apps.athletes.models import SportsSchool

        for a, sc in Athlete.objects.filter(pk__in=ids).exclude(school=None).values_list("pk", "school_id"):
            members[sc].add(a)
        names = {x.pk: str(x) for x in SportsSchool.objects.filter(pk__in=list(members))}
    else:
        from apps.accounts.models import Region

        for a, r in Athlete.objects.filter(pk__in=ids).values_list("pk", "region_id"):
            members[r].add(a)
        names = {r.pk: r.name for r in Region.objects.filter(pk__in=list(members))}
    orgs = []
    for k, ms in members.items():
        nk = [a for a in ms if squad_level(team[a][year]) == 0]
        new_nk = [a for a in nk if not any(squad_level(s) == 0 for y, s in team[a].items() if y < year)]
        orgs.append({"name": names.get(k, "—"), "all": len(ms), "nk": len(nk), "new_nk": len(new_nk),
                     "staj": sum(1 for a in ms if squad_level(team[a][year]) == 1),
                     "res": sum(1 for a in ms if squad_level(team[a][year]) == 2)})
    orgs.sort(key=lambda r: (-r["nk"], -r["all"]))
    # состав года без стартов в базе за этот год — вероятно травма или старты не внесены
    started = set(ProtocolResult.objects.filter(date__year=year, athlete_id__in=ids).values_list("athlete_id", flat=True))
    silent = Athlete.objects.filter(pk__in=[a for a in ids if a not in started]).select_related("region").order_by("last_name")
    return {"empty": False, "years": years, "counts": counts, "totals": [sum(c[i] for c in counts.values())
            for i in range(len(years))], "flow": flow, "pipe": pipe, "ages": ages, "orgs": orgs[:100],
            "silent": [(a, team[a.pk][year]) for a in silent], "in_year": len(ids)}
