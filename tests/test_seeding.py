import random
from decimal import Decimal

import pytest

from apps.protocols.services.seeding import (
    BibPerson,
    Starter,
    assign_bibs,
    draw_lanes,
    plan_event,
    rank_by_seed,
    split_into_heats,
)


def starters(*seeds):
    return [Starter(key=i, seed=None if s is None else Decimal(str(s))) for i, s in enumerate(seeds, start=1)]


def test_rank_by_seed_time_and_distance():
    rng = random.Random(1)
    run = rank_by_seed(starters(10.9, None, 10.5, 10.7), lower_is_better=True, rng=rng)
    assert [s.key for s in run] == [3, 4, 1, 2]
    jump = rank_by_seed(starters(7.1, 7.5, None, 6.9), lower_is_better=False, rng=rng)
    assert [s.key for s in jump] == [2, 1, 4, 3]


def test_split_into_heats_serpentine():
    ranked = starters(*range(1, 13))  # 12 спортсменов, ключи по силе
    heats = split_into_heats(ranked, per_heat=6)
    assert [[s.key for s in h] for h in heats] == [[1, 4, 5, 8, 9, 12], [2, 3, 6, 7, 10, 11]]
    heats = split_into_heats(ranked, per_heat=5)
    assert [len(h) for h in heats] == [4, 4, 4]
    assert [h[0].key for h in heats] == [1, 2, 3]


@pytest.mark.parametrize("seed", range(20))
def test_tr20_lane_groups(seed):
    ranked = starters(*range(1, 9))
    lanes = draw_lanes(ranked, 8, random.Random(seed))
    assert sorted(lanes[k] for k in (1, 2, 3, 4)) == [3, 4, 5, 6]
    assert sorted(lanes[k] for k in (5, 6)) == [7, 8]
    assert sorted(lanes[k] for k in (7, 8)) == [1, 2]


def test_lanes_vary_between_draws():
    ranked = starters(*range(1, 9))
    draws = {tuple(sorted(draw_lanes(ranked, 8, random.Random(s)).items())) for s in range(10)}
    assert len(draws) > 1


def test_six_lanes_and_short_field():
    lanes = draw_lanes(starters(1, 2, 3, 4, 5), 6, random.Random(3))
    assert sorted(lanes[k] for k in (1, 2, 3, 4)) == [3, 4, 5, 6]
    assert lanes[5] in (1, 2)
    with pytest.raises(ValueError):
        draw_lanes(starters(*range(1, 8)), 6, random.Random(0))


def test_plan_event_track_and_field():
    rng = random.Random(7)
    track = plan_event(starters(*[10 + i / 10 for i in range(14)]), lower_is_better=True, lanes=8, per_heat=None,
                       rng=rng)
    assert [len(h.starters) for h in track] == [7, 7]
    assert all(set(h.positions.values()) <= set(range(1, 9)) for h in track)

    field = plan_event(starters(7.1, 7.0, 6.5, None), lower_is_better=False, lanes=None, per_heat=None, rng=rng)
    assert len(field) == 1
    assert sorted(field[0].positions.values()) == [1, 2, 3, 4]


def test_assign_bibs_alphabetical_within_region_and_keeps_existing():
    people = [
        BibPerson(1, 20, "Витебская", "Яковлев", "Иван"),
        BibPerson(2, 10, "Брестская", "Петров", "Пётр"),
        BibPerson(3, 10, "Брестская", "Андреев", "Олег"),
        BibPerson(2, 10, "Брестская", "Петров", "Пётр"),  # второй вид того же спортсмена
    ]
    assert assign_bibs(people) == {3: 1, 2: 2, 1: 3}
    assert assign_bibs(people, start=100, taken={1: 101}) == {1: 101, 3: 100, 2: 102}


def test_result_format_and_spec():
    from apps.competitions.services.results import format_result, result_spec

    sprint = result_spec("run", "run-60", 60, "time")
    assert (sprint.mask, sprint.minutes) == ("сс.сс", False)
    assert format_result(Decimal("7.251"), "time", sprint) == "7.26"  # округление вверх
    middle = result_spec("run", "run-1500", 1500, "time")
    assert format_result(Decimal("238.4"), "time", middle) == "3:58.40"
    walk = result_spec("walk", "walk-20km", 20000, "time")
    assert (walk.mask, format_result(Decimal("5130.2"), "time", walk)) == ("ч:мм:сс", "1:25:31")
    jump = result_spec("jump_h", "long-jump", None, "distance")
    assert (jump.mask, format_result(Decimal("7.4"), "distance", jump)) == ("м.см", "7.40")


def test_short_heat_uses_consecutive_lanes_from_two():
    for seed in range(8):
        lanes = draw_lanes(starters(1, 2, 3), 6, random.Random(seed))
        assert sorted(lanes.values()) == [2, 3, 4]
        lanes = draw_lanes(starters(1, 2, 3, 4), 8, random.Random(seed))
        assert sorted(lanes.values()) == [2, 3, 4, 5]
    full = draw_lanes(starters(*range(1, 7)), 6, random.Random(1))
    assert sorted(full.values()) == [1, 2, 3, 4, 5, 6]
