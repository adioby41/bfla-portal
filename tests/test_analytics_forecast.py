"""Прогноз результатов кандидатов в сборную: чистые функции модели, проверка на прошлых сезонах, вкладка и CSV."""

from datetime import date

import pytest
from django.urls import reverse

from apps.accounts.models import Region
from apps.analytics import forecast as f
from apps.analytics.models import QualifyingStandard
from apps.athletes.models import Athlete, NationalTeamEntry
from apps.athletes.services.protocol_results import load
from apps.competitions.models import Discipline


def test_change_and_apply_both_directions():
    assert round(f.change(10.0, 9.9, True), 3) == 1.0          # бег: быстрее — плюс
    assert round(f.change(7.0, 7.07, False), 3) == 1.0         # прыжок: дальше — плюс
    assert round(f.apply(10.0, 1.0, True), 3) == 9.9
    assert round(f.apply(7.0, 1.0, False), 3) == 7.07


def test_bands_and_family():
    assert f.age_band(12) == "≤13" and f.age_band(19) == "19" and f.age_band(24) == "23–25" and f.age_band(40) == "35+"
    assert f.gap_band(0) == "pb" and f.gap_band(1.5) == "≤2" and f.gap_band(4) == "≤5" and f.gap_band(9) == ">5"
    assert f.trend_band(None) == "new" and f.trend_band(3) == "up" and f.trend_band(-3) == "down"
    assert f.family("run", 100) == "sprint" and f.family("run", 800) == "endurance" and f.family("throw", None) == "throws"


def test_quantile():
    assert f.quantile([1.0, 2.0, 3.0, 4.0, 5.0], 0.5) == 3.0
    assert f.quantile([0.0, 10.0], 0.1) == 1.0


def test_cells_fall_back_to_wider_group():
    cells = f.Cells(min_cell=3)
    narrow = f.keys("sprint", "M", 18, 0, 2.0)
    other = f.keys("sprint", "F", 18, 0, 2.0)
    for v in (1.0, 2.0):
        cells.add(narrow, v)
    for v in (3.0, 4.0):
        cells.add(other, v)
    cells.add(narrow, 99.0)                      # больше 25% — ошибка в данных, не берём
    changes, level = cells.lookup(narrow)
    assert level == 1 and changes == [1.0, 2.0, 3.0, 4.0]   # мужчин мало — общая группа без пола


def test_predict_and_probability():
    changes = sorted([-2.0, -1.0, 0.0, 1.0, 2.0, 3.0, 4.0, 5.0, 6.0, 7.0])
    p = f.predict(10.0, True, changes)
    assert round(p.expected, 3) == round(f.apply(10.0, 2.5, True), 3)
    assert p.lo > p.expected > p.hi                         # в беге худшая граница — большее время
    assert f.probability(10.0, True, changes, 9.8) == 0.6   # нужно +2%: подходят 2..7
    assert f.probability(7.0, False, changes, 7.0) == 0.8   # удержать уровень: 0 и лучше
    assert f.probability(10.0, True, [], 9.8) is None


def _series(values: dict[int, float]) -> dict:
    return {y: f.Point(v, f"{v:.2f}", 2) for y, v in values.items()}


def test_backtest_beats_sb_when_juniors_improve():
    """Юниоры стабильно прибавляют 2% в год — модель это выучит и обгонит правило «= СБ прошлого сезона»."""
    series, meta = {}, {}
    for i in range(60):
        vals, v = {}, 12.0 + i * 0.01
        for y in range(2014, 2021):
            vals[y] = v
            v *= 0.98
        series[(i, 1, "")] = _series(vals)
        meta[(i, 1)] = ("sprint", "M", 2000, True)
    acc = f.backtest(series, meta, [2019, 2020], min_cell=10)
    assert acc[("all",)]["model"] < acc[("all",)]["sb"]
    assert acc[("all",)]["gain"] > 90
    assert acc[(1, "M")]["n"] == 120


def test_eligible_groups():
    assert f.eligible("U20", "U18") and f.eligible("U20", "U20") and not f.eligible("U20", "U23")
    assert f.eligible("SEN", "U20") and not f.eligible("SEN", "U16")
    assert f.eligible("U23", "U23") and not f.eligible("U23", "U20")


def _rec(a, day, t):
    return {"file": "x.pdf", "comp": "Чемпионат", "date": day, "code": "run-100", "sex": a.sex, "round": "",
            "header": "100 м", "last": a.last_name, "first": a.first_name, "dob": a.birth_date.isoformat(),
            "result": f"{t:.2f}", "value": t, "wind": "", "place": 1}


@pytest.fixture
def team(db):
    brest = Region.objects.get(name="Брестская")
    recs, people = [], []
    for i in range(50):
        a = Athlete.objects.create(last_name=f"Бегун{i}", first_name="Иван", sex="M", birth_date=date(2006, 1, 1 + i % 28),
                                   region=brest)
        people.append(a)
        t = 11.6 + i * 0.02
        for y in range(2019, 2027):
            recs.append(_rec(a, f"{y}-06-01", t))
            t = round(t * 0.99, 2)
    load(recs)
    NationalTeamEntry.objects.create(athlete=people[0], year=2026, section="Национальная команда (основной состав)")
    QualifyingStandard.objects.create(name="ЧЕ U23 2027", discipline=Discipline.objects.get(code="run-100"), sex="M",
                                      group="U23", result="10.80", final_result="10.60", season=2027)
    return people


def test_forecast_rows_and_accuracy(team):
    data = f.forecast(2027)
    leader = next(r for r in data["rows"] if r["athlete"] == team[0].pk)
    assert leader["squad"] == "НК основной"
    assert float(leader["expected"]) < float(leader["sb"])          # все растут — прогноз лучше СБ
    check = leader["checks"][0]
    assert check["name"] == "ЧЕ U23 2027" and check["p"] is not None and check["p_final"] is not None
    assert data["accuracy"]["all"]["model"] <= data["accuracy"]["all"]["sb"]
    assert data["standards"] == 1


def test_forecast_tab_and_csv(admin_client, team):
    url = reverse("analytics:progress")
    r = admin_client.get(url, {"tab": "forecast", "target": 2027})
    assert r.status_code == 200
    assert "Прогноз на 2027 год" in r.content.decode() and "Бегун0" in r.content.decode()
    r = admin_client.get(url, {"tab": "forecast", "target": 2027, "csv": "1", "only": "squad"})
    body = b"".join(r.streaming_content).decode()
    assert "Вероятность норматива" in body and "Бегун0" in body and "Бегун10" not in body


def test_leaders_get_narrower_range_than_the_rest():
    """У сильнейших страны результат за год меняется мало, у остальных — сильно: диапазон лидера должен быть уже."""
    import random

    rnd = random.Random(1)
    cells = f.Cells(min_cell=10)
    for _ in range(200):
        cells.add(f.keys("sprint", "M", 25, 0, 0.0, rank=3, starts=6), rnd.uniform(-1, 1))
        cells.add(f.keys("sprint", "M", 25, 0, 0.0, rank=100, starts=6), rnd.uniform(-8, 8))
    top = f.predict(10.5, True, *cells.lookup(f.keys("sprint", "M", 25, 0, 0.0, rank=2, starts=6)))
    rest = f.predict(10.5, True, *cells.lookup(f.keys("sprint", "M", 25, 0, 0.0, rank=60, starts=6)))
    assert top.lo - top.hi < (rest.lo - rest.hi) / 4
    assert top.lo50 - top.hi50 < top.lo - top.hi             # вероятный диапазон уже широкого


def test_rank_in_country(team):
    series, _, _ = f.load_series()
    d = Discipline.objects.get(code="run-100").pk
    assert series[(team[0].pk, d, "")][2026].rank == 1 and series[(team[49].pk, d, "")][2026].rank == 50


def test_theil_sen_and_project():
    from apps.analytics import champs as c

    pts = [(2009, 10.0), (2011, 10.2), (2013, 10.4), (2015, 30.0), (2017, 10.8), (2019, 11.0)]     # выброс почти не сдвигает наклон
    assert round(c.theil_sen(pts), 3) == 0.1
    pr = c.project([(2019, 10.0), (2022, 10.3), (2023, 10.4), (2025, 10.6)], 2027)
    assert pr["level"] == 10.4 and round(pr["value"], 2) == round(10.4 + pr["slope"] * (2027 - 2023), 2)


def test_trends_from_data_file(db):
    from apps.analytics import champs as c

    t = c.trends(2027)
    m100 = t[("WCH", "run-100", "M")]
    assert m100["year"] == 2027 and 9.9 < m100["eighth"]["value"] < 10.3
    assert t[("ECH", "shot-put", "M")]["year"] == 2028


def test_finals_probability_in_forecast(team):
    leader = next(r for r in f.forecast(2027)["rows"] if r["athlete"] == team[0].pk)
    assert [x["name"] for x in leader["finals"]][:1] == ["ЧМ 2027"]
    assert leader["finals"][0]["p"] == 0                       # 10.9 на 100 м — до финала ЧМ далеко


def test_championship_data_sexes_match_portal(db):
    from apps.analytics import champs as c

    assert {r["sex"] for r in c.rows()} == {"M", "F"}
    assert ("WCH", "hammer", "F") in c.trends(2027)
