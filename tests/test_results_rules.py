"""Этап 4, чистые правила: парсер .lif, округление, фальстарт, ветер, места с равенством."""

import json
from decimal import Decimal as D
from pathlib import Path

from apps.lynx.services.lif import parse_lif, parse_time
from apps.protocols.services import results as r

FIXTURES = Path(__file__).parent / "fixtures"


def test_lif_10000m_men():
    lif = parse_lif((FIXTURES / "lynx" / "001-1-01.lif").read_bytes())
    assert (lif.event, lif.round, lif.heat, lif.name, lif.distance) == (1, 1, 1, "10000m", 10000)
    first = lif.rows[0]
    assert (first.place, first.bib, first.lane, first.last_name, first.first_name) == (1, 27, 1, "Krauchenia", "Siarhei")
    assert first.affiliation_code == "Mi" and first.sex == "M"
    assert first.time == D("1760.857") and first.time_text == "29:20.857"
    assert [row.place for row in lif.rows[:3]] == [1, 2, 3]


def test_lif_women_file_and_zero_check():
    lif = parse_lif((FIXTURES / "lynx" / "002-1-01.lif").read_bytes())
    assert lif.event == 2 and lif.rows[0].sex == "F" and lif.rows[0].bib == 672
    assert parse_lif((FIXTURES / "lynx" / "zero_check.lif").read_bytes()) is None
    assert parse_lif("") is None


def test_lif_statuses():
    lif = parse_lif("5,1,1,100m,\"+1,2\",,,,,100,10:00:00.000\n"
                    "1,10,4,Ivanov,Ivan,Br,10.391,,,0.152,,,M\n"
                    "DNF,11,5,Petrov,Pyotr,Vt,,,,,,,M\n")
    assert lif.wind == D("1.2") and lif.rows[0].reaction == D("0.152")
    assert lif.rows[1].status == "DNF" and lif.rows[1].place is None and lif.rows[1].time is None


def test_parse_and_format_time():
    assert parse_time("29:20.857") == D("1760.857")
    assert parse_time("1:02:03.45") == D("3723.45")
    assert r.round_time_up(D("10.391")) == D("10.40") and r.round_time_up(D("10.390")) == D("10.39")
    assert r.format_time(D("10.391")) == "10.40"
    assert r.format_time(D("1760.857")) == "29:20.86"
    assert r.format_time(D("3723.45")) == "1:02:03.45"
    assert r.format_time(D("61.5")) == "1:01.50"


def test_false_start_and_wind():
    assert r.is_false_start(D("0.099")) and not r.is_false_start(D("0.100")) and not r.is_false_start(None)
    assert not r.is_false_start(D("0"))  # нулевая реакция в файле: данных нет
    assert r.wind_not_for_records(D("2.1")) and not r.wind_not_for_records(D("2.0"))
    assert not r.wind_not_for_records(None) and not r.wind_not_for_records(D("-3.0"))


def test_track_places_match_expected_100m_final():
    expected = json.loads((FIXTURES / "expected_100m_men_2026.json").read_text(encoding="utf-8"))["final"]
    shuffled = [(row["bib"], D(str(row["result"]))) for row in reversed(expected)]
    shuffled.append((999, None))
    ranked = r.rank_track(shuffled)
    by_bib = {x.key: x.place for x in ranked}
    assert all(by_bib[row["bib"]] == row["place"] for row in expected)
    assert by_bib[999] is None


def test_track_photo_finish_uses_thousandths():
    ranked = r.rank_track([("a", D("10.395")), ("b", D("10.391"))])
    assert [(x.key, x.place) for x in ranked] == [("b", 1), ("a", 2)]
    assert r.round_time_up(D("10.395")) == r.round_time_up(D("10.391")) == D("10.40")


def test_track_equal_times_without_thousandths_share_place():
    ranked = r.rank_track([("a", D("7.13")), ("b", D("7.13")), ("c", D("7.20"))])
    assert [(x.key, x.place) for x in ranked] == [("a", 1), ("b", 1), ("c", 3)]


def test_horizontal_places_match_expected_long_jump():
    expected = json.loads((FIXTURES / "expected_long_jump_men_2026.json").read_text(encoding="utf-8"))["scored_top8"]
    items = [(row["bib"], [D(str(row["result"]))]) for row in reversed(expected)]
    ranked = r.rank_horizontal(items)
    assert [x.key for x in ranked] == [row["bib"] for row in expected]
    assert [x.place for x in ranked] == [row["place"] for row in expected]


def test_horizontal_tie_breaks_by_next_best_attempt():
    ranked = r.rank_horizontal([("a", [D("7.00"), D("6.80")]), ("b", [D("7.00"), D("6.90")]),
                                ("c", [D("7.00"), D("6.90")]), ("d", [])])
    assert [(x.key, x.place) for x in ranked] == [("b", 1), ("c", 1), ("a", 3), ("d", None)]


def test_vertical_places():
    def rec(**heights):
        return r.HeightRecord({D(h.replace("_", ".")[1:]): a for h, a in heights.items()})

    items = [
        ("fewer-fails-total", rec(h1_86="O", h1_91="XO", h1_95="XXO", h1_99="XXX")),   # 1.95 с третьей попытки
        ("clean", rec(h1_86="O", h1_91="O", h1_95="XO", h1_99="XXX")),                 # 1.95 со второй попытки, неудач меньше
        ("lower", rec(h1_86="XO", h1_91="XXO", h1_95="XXX")),                          # 1.91
        ("none", rec(h1_86="XXX")),
    ]
    ranked = r.rank_vertical(items)
    assert [(x.key, x.place) for x in ranked] == [("clean", 1), ("fewer-fails-total", 2), ("lower", 3), ("none", None)]


def test_vertical_full_tie():
    a = r.HeightRecord({D("1.90"): "XO", D("1.95"): "XXX"})
    b = r.HeightRecord({D("1.90"): "XO", D("1.95"): "XXX"})
    ranked = r.rank_vertical([("a", a), ("b", b)])
    assert [x.place for x in ranked] == [1, 1]


def test_time_precision_by_timing_and_place():
    """Правило 9 WA: стадион 0,01, ручной 0,1, больше 10 000 м 0,1, вне стадиона целая секунда."""
    assert r.time_step("run", 100) == D("0.01") and r.time_step("run", 10000) == D("0.01")
    assert r.time_step("run", 25000) == D("0.1")
    assert r.time_step("run", 100, manual=True) == D("0.1")
    assert r.time_step("walk", 20000) == D(1) and r.time_step("walk", 10000) == D("0.01")
    assert r.time_step("walk", 50000, manual=True) == D(1)
    assert r.format_time(D("1577.533")) == "26:17.54"                       # пример из правил
    assert r.format_time(D("3566.322"), D("0.1")) == "59:26.4"
    assert r.format_time(D("7784.322"), D(1)) == "2:09:45"
    assert r.format_time(D("10.11"), D("0.1")) == "10.2"
    assert r.format_time(D("7784.3"), D(1)) == "2:09:45"


def test_wind_rounds_up_toward_plus():
    assert r.round_wind(D("2.03")) == D("2.1") and r.round_wind(D("-2.03")) == D("-2.0")
    assert r.round_wind(D("1.0")) == D("1.0") and r.round_wind(D("-0.01")) == D("0.0")
