"""Командный зачёт по положению БФЛА: чистые функции, без обращения к базе.

Системы подсчёта (выбираются в настройках соревнования):
  table1  таблица № 1: 8-7-6-5-4-3-2-1, коэффициенты МС ×1,5 и МСМК ×2; побеждает наибольшая сумма;
  table2  таблица № 2: 7-6-5-4-3-2-1; побеждает наибольшая сумма;
  custom  своя таблица очков по местам; побеждает наибольшая сумма;
  places  по местам: 1 место = 1 очко и т.д., в эстафете 1, 3, 5, 7...; неучастие: последнее место + 5,
          сход: последнее место + 2; побеждает наименьшая сумма.
Очки получают только старты с отметкой «к». Рекорд РБ +12, многоборье ×2 одним результатом, минимальный разряд
для очков, N лучших результатов плюс эстафеты, двойная принадлежность 1 и 0,5, участник эстафеты национальной
команды даёт области 4 очка. Равенство очков по числу 1-х, 2-х и далее мест."""

from collections import defaultdict
from dataclasses import dataclass, field
from decimal import Decimal

TABLES = {1: [8, 7, 6, 5, 4, 3, 2, 1], 2: [7, 6, 5, 4, 3, 2, 1]}
RANK_ORDER = ["МСМК", "МС", "КМС", "1", "2", "3", "1юн", "2юн", "3юн"]
RANK_COEFFICIENT = {"МСМК": Decimal(2), "МС": Decimal("1.5")}
TEAM = "k"


SYSTEMS = {
    "table1": "Таблица № 1: 8-7-6-5-4-3-2-1, коэффициенты МС и МСМК, больше очков лучше",
    "table2": "Таблица № 2: 7-6-5-4-3-2-1, больше очков лучше",
    "custom": "Своя таблица очков по местам, больше очков лучше",
    "places": "По местам: 1 место = 1 очко, меньше очков лучше (неучастие и сход со штрафом)",
}


@dataclass
class Scoring:
    system: str = "table1"
    custom_points: list[int] = field(default_factory=list)  # для системы custom: очки за 1, 2, 3... место
    table: int = 1  # устаревший способ выбрать таблицу № 1 или № 2: system важнее
    best_n: int | None = None     # None: идут все результаты
    relays: int = 0               # сколько эстафет добавляется к N лучшим
    relays_in_best: bool = False  # эстафеты входят в N лучших (спартакиада ДЮСШ: 12 лучших вместе с эстафетами)
    min_rank: str = ""            # «» без условия, иначе не ниже этого разряда
    dns_penalty: int = 5          # по местам: неучастие = последнее место + 5
    dnf_penalty: int = 2          # по местам: сход = последнее место + 2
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
    relay_ranked: bool = False    # у эстафеты есть нормы разрядов (4×100, 4×400): минимальный разряд проверяется
    combined: bool = False
    national_relay: bool = False  # участник эстафеты национальной команды
    voided: bool = False          # очки сняты вручную или аннулированы (с причиной)
    status: str = ""              # DNS, DNF, DQ, NM или пусто
    event_last: int = 0           # последнее занятое место в виде (для штрафов по местам)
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


def lower_wins(scoring: Scoring) -> bool:
    return scoring.system == "places"


def _table(scoring: Scoring) -> list[int]:
    if scoring.system == "custom":
        return list(scoring.custom_points)
    if scoring.system == "table2" or (scoring.system == "table1" and scoring.table == 2):
        return TABLES[2]
    return TABLES[1]


def rank_index(rank: str) -> int:
    return RANK_ORDER.index(rank) if rank in RANK_ORDER else len(RANK_ORDER)


def places_points(result: Result, scoring: Scoring) -> Decimal:
    """Система «по местам»: очки это место, у эстафеты 1, 3, 5...; неучастие и сход со штрафом."""
    last = result.event_last
    if result.status == "DNS":
        return Decimal(last + scoring.dns_penalty)
    if result.status in ("DNF", "DQ", "NM"):
        return Decimal(last + scoring.dnf_penalty)
    if result.place is None:
        return Decimal(0)
    return Decimal(2 * result.place - 1 if result.relay else result.place)


def base_points(result: Result, scoring: Scoring) -> Decimal:
    """Очки результата до разделения между командами."""
    if result.participation != TEAM or result.voided:
        return Decimal(0)
    if result.national_relay:
        return Decimal(scoring.national_relay_points)
    if lower_wins(scoring):
        return places_points(result, scoring)
    if result.place is None:
        return Decimal(0)
    table = _table(scoring)
    points = Decimal(table[result.place - 1]) if 1 <= result.place <= len(table) else Decimal(0)
    if points and scoring.min_rank and (not result.relay or result.relay_ranked) and rank_index(result.rank) > rank_index(scoring.min_rank):
        points = Decimal(0)  # нужного разряда нет: очков нет
    if scoring.system == "table1" and scoring.table == 1:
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
        if points <= 0 and not (lower_wins(scoring) and result.participation == TEAM and not result.voided):
            continue
        for team, coefficient in result.teams:
            scored[team].append(Scored(result, team, points * coefficient))

    totals = []
    for team, items in scored.items():
        sign = 1 if lower_wins(scoring) else -1  # по местам берутся наименьшие суммы, по таблицам наибольшие
        regular = sorted((s for s in items if not s.result.relay), key=lambda s: sign * s.points)
        relays = sorted((s for s in items if s.result.relay), key=lambda s: sign * s.points)
        if scoring.best_n is not None and scoring.relays_in_best:
            regular = sorted(regular + relays, key=lambda s: sign * s.points)[: scoring.best_n]
            relays = []
        elif scoring.best_n is not None:
            regular, relays = regular[: scoring.best_n], relays[: scoring.relays]
        counted = regular + relays
        places: dict[int, int] = defaultdict(int)
        for s in counted:
            if s.result.place:
                places[s.result.place] += 1
        totals.append(TeamTotal(team, sum((s.points for s in counted), Decimal(0)), counted, dict(places)))

    return rank_totals(totals, scoring)


def rank_totals(totals: list[TeamTotal], scoring: Scoring) -> list[TeamTotal]:
    """Места команд: по таблицам побеждает наибольшая сумма, по местам наименьшая; при равенстве больше 1-х, 2-х
    и далее мест. Отдельно для каждой группы (городские и районные школы) — тот же порядок внутри группы."""
    def key(t: TeamTotal):
        return ((t.total if lower_wins(scoring) else -t.total), *[-t.places.get(p, 0) for p in range(1, 9)])

    totals = sorted(totals, key=key)
    for i, t in enumerate(totals):
        t.rank = totals[i - 1].rank if i and key(totals[i - 1]) == key(t) else i + 1
    return totals


def split_groups(totals: list[TeamTotal], group_of: dict[str, str], titles: list[tuple[str, str]],
                 scoring: Scoring) -> list[tuple[str, list[TeamTotal]]]:
    """Итог по группам (спартакиада ДЮСШ: городские и районные школы). Очки за места разыгрываются в общем протоколе
    вида, делятся только итоги; места команд считаются внутри своей группы."""
    out = []
    for code, title in titles:
        part = [TeamTotal(t.team, t.total, t.counted, t.places) for t in totals if group_of.get(t.team) == code]
        out.append((title, rank_totals(part, scoring)))
    return out
