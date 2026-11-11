"""Разбивка на забеги, жеребьёвка дорожек и порядка, нагрудные номера. Чистые функции."""

import math
import random
from dataclasses import dataclass, field
from decimal import Decimal


@dataclass
class Starter:
    key: int  # id строки заявки
    seed: Decimal | None = None  # заявочный результат числом
    athlete_id: int = 0


@dataclass
class HeatPlan:
    number: int
    starters: list[Starter] = field(default_factory=list)
    # key → дорожка (беговые с дорожками) или порядковый номер
    positions: dict[int, int] = field(default_factory=dict)


def rank_by_seed(starters: list[Starter], lower_is_better: bool, rng: random.Random) -> list[Starter]:
    """Лучшие заявочные первыми. Без результата в конце, между собой по жребию."""
    with_seed = [s for s in starters if s.seed is not None]
    without = [s for s in starters if s.seed is None]
    with_seed.sort(key=lambda s: s.seed, reverse=not lower_is_better)
    rng.shuffle(without)
    return with_seed + without


def heat_count(n: int, per_heat: int) -> int:
    return max(1, math.ceil(n / per_heat))


def split_into_heats(ranked: list[Starter], per_heat: int) -> list[list[Starter]]:
    """Распределение «змейкой» по заявочным результатам (WA 20.3.3): 1-2-3-3-2-1-1-2-3…"""
    count = heat_count(len(ranked), per_heat)
    heats: list[list[Starter]] = [[] for _ in range(count)]
    order = list(range(count)) + list(range(count - 1, -1, -1))
    for i, starter in enumerate(ranked):
        heats[order[i % len(order)]].append(starter)
    return heats


# Группы жеребьёвки дорожек по TR 20: (сколько лучших, на какие дорожки)
LANE_GROUPS = {
    8: [(4, [3, 4, 5, 6]), (2, [7, 8]), (2, [1, 2])],
    9: [(3, [4, 5, 6]), (2, [7, 8]), (2, [2, 3]), (2, [1, 9])],
    6: [(4, [3, 4, 5, 6]), (2, [1, 2])],
    7: [(4, [3, 4, 5, 6]), (1, [7]), (2, [1, 2])],
    5: [(3, [3, 4, 5]), (2, [1, 2])],
    4: [(2, [3, 4]), (2, [1, 2])],
}


def draw_lanes(ranked: list[Starter], lanes: int, rng: random.Random) -> dict[int, int]:
    """Дорожки по TR 20: лучшие 4 жребием на 3-6, следующие 2 на 7-8, последние 2 на 1-2.

    Если спортсменов меньше, чем дорожек, дорожки идут подряд без пропусков, со второй: трое занимают 2, 3, 4,
    пятеро на шести дорожках 2-6. Группы жеребьёвки сохраняются внутри занятых дорожек.
    Для другого числа дорожек жребий среди занятых.
    """
    if len(ranked) > lanes:
        raise ValueError(f"в забеге {len(ranked)} спортсменов, а дорожек {lanes}")
    count = len(ranked)
    first = 2 if count + 1 <= lanes else 1
    used = set(range(first, first + count))
    result: dict[int, int] = {}
    groups = LANE_GROUPS.get(lanes)
    if groups is None:
        pool = sorted(used)
        rng.shuffle(pool)
        return {s.key: pool[i] for i, s in enumerate(ranked)}
    rest = list(ranked)
    for _, group_lanes in groups:
        avail = [lane for lane in group_lanes if lane in used]
        chunk, rest = rest[:len(avail)], rest[len(avail):]
        rng.shuffle(avail)
        for starter, lane in zip(chunk, avail):
            result[starter.key] = lane
    for starter, lane in zip(rest, sorted(used - set(result.values()))):   # группы не покрыли занятые дорожки
        result[starter.key] = lane
    return result


def draw_order(starters: list[Starter], rng: random.Random) -> dict[int, int]:
    """Порядок выступления (технические виды) или стартовый порядок без дорожек: жребий."""
    shuffled = list(starters)
    rng.shuffle(shuffled)
    return {s.key: i for i, s in enumerate(shuffled, start=1)}


def plan_event(starters: list[Starter], *, lower_is_better: bool, lanes: int | None, per_heat: int | None,
               rng: random.Random) -> list[HeatPlan]:
    """Стартовый протокол вида: забеги и дорожки (бег) или один поток с порядком (техника)."""
    ranked = rank_by_seed(starters, lower_is_better, rng)
    size = lanes or per_heat or max(len(ranked), 1)
    plans = []
    for number, heat in enumerate(split_into_heats(ranked, size), start=1):
        plan = HeatPlan(number=number, starters=heat)
        plan.positions = draw_lanes(heat, lanes, rng) if lanes else draw_order(heat, rng)
        plans.append(plan)
    return plans


@dataclass
class BibPerson:
    athlete_id: int
    region_order: int
    region: str
    last_name: str
    first_name: str


def assign_bibs(people: list[BibPerson], start: int = 1, taken: dict[int, int] | None = None,
                end: int | None = None) -> dict[int, int]:
    """Нагрудные номера по алфавиту внутри области, один номер на всё соревнование.

    Уже выданные номера (taken: athlete_id → номер) сохраняются, новые продолжают нумерацию.
    end: последний номер диапазона соревнования; если номеров не хватает, ValueError.
    """
    taken = dict(taken or {})
    used = set(taken.values())
    number = start
    unique = {p.athlete_id: p for p in people}
    for person in sorted(unique.values(), key=lambda p: (p.region_order, p.region, p.last_name, p.first_name)):
        if person.athlete_id in taken:
            continue
        while number in used:
            number += 1
        if end is not None and number > end:
            raise ValueError(f"не хватает нагрудных номеров: диапазон {start}-{end}, участников {len(unique)}")
        taken[person.athlete_id] = number
        used.add(number)
    return taken
