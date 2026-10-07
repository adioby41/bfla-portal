"""PB и SB из профилей World Athletics: сопоставление, разбор, замена только лучшим."""

from datetime import date
from decimal import Decimal

import pytest

from apps.accounts.models import Region
from apps.athletes.models import Athlete, PersonalBest, SeasonBest
from apps.athletes.services import wa_bests
from apps.competitions.models import Discipline


def _result(discipline, mark, on, wind=None, venue="Minsk (BLR)"):
    return {"discipline": discipline, "mark": mark, "wind": wind, "date": on, "venue": venue, "competition": "",
            "indoor": False, "not_legal": False}


@pytest.fixture
def row(db):
    athlete = Athlete.objects.create(last_name="Гурин", first_name="Артём", sex="M", birth_date=date(1998, 2, 17),
                                     region=Region.objects.get(name="Гродненская"))
    return athlete, {
        "name": "Гурин Артем", "birth_date": "17.02.1998", "wa_url": "https://worldathletics.org/athletes/belarus/x-1",
        "pb": [_result("Long Jump", "7.89", "06 JUN 2019", "+1.1"), _result("Long Jump", "7.89=", "01 JUL 2019"),
               _result("Long Jump", "7.80", "01 JUL 2018"), _result("60 Metres", "6.92", "21 JAN 2023"),
               _result("Hammer Throw (5kg)", "50.00", "01 JUN 2015"), _result("4x100 Metres Relay", "39.00", "01 JUN 2015")],
        "sb": [_result("Long Jump", "7.80", "05 JUN 2026", "+0.3")],
    }


def test_discipline_codes():
    assert wa_bests.discipline_code("100 Metres") == "run-100"
    assert wa_bests.discipline_code("200 Metres Short Track") == "run-200-sh"
    assert wa_bests.discipline_code("60 Metres Hurdles") == "hurdles-60"
    assert wa_bests.discipline_code("3000 Metres Steeplechase") == "steeple-3000"
    assert wa_bests.discipline_code("Hammer Throw") == "hammer"
    assert wa_bests.discipline_code("Hammer Throw (5kg)") is None
    assert wa_bests.discipline_code("4x100 Metres Relay") is None
    assert wa_bests.parse_date("05 JUN 2026") == date(2026, 6, 5)
    assert wa_bests.clean_mark("2.37=") == "2.37"


def test_plan_picks_best_and_skips_variants(row):
    athlete, data = row
    items, notes = wa_bests.plan([data, {"name": "Нет Такого", "birth_date": "01.01.2000", "wa_url": "u", "pb": [
        _result("Long Jump", "5.00", "01 JUN 2020")], "sb": []}, {"name": "Без Ссылки", "birth_date": "01.01.2000",
                                                                  "wa_url": ""}])
    by = {(i.kind, i.discipline.code): i for i in items}
    assert set(by) == {("PB", "long-jump"), ("PB", "run-60"), ("SB", "long-jump")}
    assert by[("PB", "long-jump")].result == "7.89" and by[("PB", "long-jump")].wind == Decimal("1.1")
    assert by[("SB", "long-jump")].on == date(2026, 6, 5)
    assert any("нет в базе" in n for n in notes) and any("нет ссылки" in n for n in notes)


def test_apply_writes_and_keeps_better_existing(row):
    athlete, data = row
    long_jump = Discipline.objects.get(code="long-jump")
    PersonalBest.objects.create(athlete=athlete, discipline=long_jump, result="8.00", value=Decimal("8.00"),
                                date=date(2020, 1, 1))
    items, _ = wa_bests.plan([data])
    assert {(i.discipline.code, i.action) for i in items if i.kind == "PB"} == {("long-jump", "keep"), ("run-60", "add")}
    assert wa_bests.apply(items) == 2  # run-60 PB и SB в длину
    assert PersonalBest.objects.get(athlete=athlete, discipline=long_jump).result == "8.00"
    assert PersonalBest.objects.get(athlete=athlete, discipline__code="run-60").result == "6.92"
    sb = SeasonBest.objects.get(athlete=athlete, discipline=long_jump)
    assert (sb.result, sb.season, sb.source) == ("7.80", 2026, "https://worldathletics.org/athletes/belarus/x-1")

    # слабее записанного заменяет только лучшее
    PersonalBest.objects.filter(discipline__code="run-60").update(result="7.10", value=Decimal("7.10"))
    items, _ = wa_bests.plan([data])
    assert {i.action for i in items if i.discipline.code == "run-60" and i.kind == "PB"} == {"replace"}
