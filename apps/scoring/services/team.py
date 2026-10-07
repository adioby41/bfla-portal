"""Командный зачёт по положению БФЛА: чистые функции, без обращения к базе.

Очки получают только старты с отметкой «к». Таблица № 1 (8-7-6-5-4-3-2-1) или № 2 (7-6-5-4-3-2-1),
коэффициенты за звание МС ×1,5 и МСМК ×2 (только таблица № 1), рекорд РБ +12, многоборье ×2 одним результатом,
минимальный разряд для очков, N лучших результатов плюс эстафеты, двойная принадлежность 1 и 0,5,
участник эстафеты национальной команды даёт области 4 очка. Равенство очков по числу 1-х, 2-х и далее мест."""

from collections import defaultdict
from dataclasses import dataclass, field
from decimal import Decimal

TABLES = {1: [8, 7, 6, 5, 4, 3, 2, 1], 2: [7, 6, 5, 4, 3, 2, 1]}
RANK_ORDER = ["МСМК", "МС", "КМС", "1", "2", "3", "1юн", "2юн", "3юн"]
RANK_COEFFICIENT = {"МСМК": Decimal(2), "МС": Decimal("1.5")}
TEAM = "k"


@dataclass
class Scoring:
    table: int = 1
    best_n: int | None = None     # None: идут все результаты
    relays: int = 0               # сколько эстафет добавляется к N лучшим
    min_rank: str = ""            # «» без условия, иначе не ниже этого разряда
    record_bonus: int = 12
    combined_coefficient: int = 2
    national_relay_points: int = 4


@dataclass
class Result:
    athlete_id: int
    event_id: int
    place: int | None
    participation: str = TEAM
    rank: str = ""
    record: bool = False
    relay: bool = False
    combined: bool = False
    national_relay: bool = False  # участник эстафеты национальной команды
    voided: bool = False          # очки сняты вручную или аннулированы (с причиной)
    # (команда, коэффициент): одна команда с 1, при двойной принадлежности вторая с 0,5
    teams: list[tuple[str, Decimal]] = field(default_factory=list)


@dataclass
class Scored:
    result: Result
    team: str
    points: Decimal


@dataclass
class TeamTotal:
    team: str
    total: Decimal
    counted: list[Scored]
    places: dict[int, int]  # сколько 1-х, 2-х и других мест среди зачётных результатов
    rank: int = 0


def rank_index(rank: str) -> int:
    return RANK_ORDER.index(rank) if rank in RANK_ORDER else len(RANK_ORDER)


def base_points(result: Result, scoring: Scoring) -> Decimal:
    """Очки результата до разделения между командами."""
    if result.participation != TEAM or result.voided:
        return Decimal(0)
    if result.national_relay:
        return Decimal(scoring.national_relay_points)
    if result.place is None:
        return Decimal(0)
    table = TABLES[scoring.table]
    points = Decimal(table[result.place - 1]) if 1 <= result.place <= len(table) else Decimal(0)
    if points and scoring.min_rank and rank_index(result.rank) > rank_index(scoring.min_rank):
        points = Decimal(0)  # нужного разряда нет: очков нет
    if scoring.table == 1:
        points *= RANK_COEFFICIENT.get(result.rank, Decimal(1))
    if points and result.record:
        points += scoring.record_bonus
    if points and result.combined:
        points *= scoring.combined_coefficient
    return points


def score(results: list[Result], scoring: Scoring) -> list[TeamTotal]:
    """Командный зачёт: итог по командам, места с учётом равенства."""
    # Многоборец идёт в зачёт только в многоборье, в других видах и эстафетах очков не даёт
    combined_athletes = {r.athlete_id for r in results if r.combined and r.participation == TEAM}
    scored: dict[str, list[Scored]] = defaultdict(list)
    for result in results:
        if result.athlete_id in combined_athletes and not result.combined:
            continue
        points = base_points(result, scoring)
        if points <= 0:
            continue
        for team, coefficient in result.teams:
            scored[team].append(Scored(result, team, points * coefficient))

    totals = []
    for team, items in scored.items():
        regular = sorted((s for s in items if not s.result.relay), key=lambda s: -s.points)
        relays = sorted((s for s in items if s.result.relay), key=lambda s: -s.points)
        if scoring.best_n is not None:
            regular, relays = regular[: scoring.best_n], relays[: scoring.relays]
        counted = regular + relays
        places: dict[int, int] = defaultdict(int)
        for s in counted:
            if s.result.place:
                places[s.result.place] += 1
        totals.append(TeamTotal(team, sum((s.points for s in counted), Decimal(0)), counted, dict(places)))

    def key(t: TeamTotal):
        return (-t.total, *[-t.places.get(p, 0) for p in range(1, 9)])

    totals.sort(key=key)
    for i, t in enumerate(totals):
        t.rank = totals[i - 1].rank if i and key(totals[i - 1]) == key(t) else i + 1
    return totals
