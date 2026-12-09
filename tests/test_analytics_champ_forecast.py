"""Прогноз чемпионата РБ в помещении: чистые функции, розыгрыш, проверка на прошлых чемпионатах, вкладка."""

import random
from datetime import date

import pytest
from django.urls import reverse

from apps.accounts.models import Region
from apps.analytics import champ_forecast as cf
from apps.athletes.models import Athlete
from apps.athletes.services.protocol_results import load


def test_round_mark_by_rules():
    assert cf.round_mark(6.7811, "run-60", True) == 6.79           # время — вверх до 0,01
    assert cf.round_mark(7.459, "long-jump", False) == 7.45         # метры — вниз
    assert round(cf.round_mark(2.17, "high-jump", False), 2) == 2.16   # высота — до сетки 3 см
    assert round(cf.round_mark(5.62, "pole-vault", False), 2) == 5.60


def test_form_winter_or_last_12_months():
    h = [(date(2025, 6, 1), 6.70), (date(2025, 12, 10), 6.85), (date(2026, 1, 20), 6.80), (date(2026, 2, 20), 6.60)]
    f = cf.form(h, date(2026, 2, 15), True)
    assert (f.source, f.base, f.starts, f.pb) == ("winter", 6.80, 2, 6.70)      # результат дня старта не берётся
    f = cf.form(h[:1], date(2026, 2, 15), True)
    assert (f.source, f.base, f.sb) == ("year", 6.70, None)
    assert cf.form(h[:1], date(2027, 2, 15), True) is None                       # больше года назад — формы нет


def _ent(a, base, spread, rank, rnd):
    f = cf.Form(base, "winter", 3, base, base)
    return cf.Entrant(a, f, sorted(rnd.uniform(-spread, spread) for _ in range(200)), 0.0, rank)


def test_simulate_probabilities():
    rnd = random.Random(3)
    ents = [_ent(1, 6.60, 0.5, 1, rnd)] + [_ent(i, 6.90 + i * 0.01, 1.0, i, rnd) for i in range(2, 9)]
    sim = cf.simulate(ents, "run-60", True, sims=2000)
    rows = {r["athlete"]: r for r in sim["rows"]}
    assert rows[1]["p1"] > 0.9                                      # явный фаворит
    for k in ("p1", "p2", "p3"):
        assert abs(sum(r[k] for r in sim["rows"]) - 1) < 1e-9       # на каждое место ровно один
    s = sim["summary"]
    assert s["winner"] < s["third"] and s["third_hi"] <= s["third"] <= s["third_lo"]
    assert 0 < s["sensation"] < 1
    assert rows[1]["hi"] < rows[1]["mu"] < rows[1]["lo"]            # в беге «лучшая» граница — меньшее время


def test_fail_rate_falls_back():
    fails = cf.Fails(min_cell=4)
    f = cf.Form(7.0, "winter", 2, 7.0, 7.0)
    for failed in (True, False, False, False):
        fails.add(cf.keys("jumps", "M", f, 2), failed)
    assert fails.rate(cf.keys("jumps", "F", f, 2)) == 0.25


def _rec(a, day, t, comp="Открытый старт", rnd="", place=None):
    return {"file": "x.pdf", "comp": comp, "date": day, "code": "run-60", "sex": a.sex, "round": rnd,
            "header": "60 м", "last": a.last_name, "first": a.first_name, "dob": a.birth_date.isoformat(),
            "result": f"{t:.2f}", "value": t, "wind": "", "place": place, "indoor": True}


@pytest.fixture
def champs(db):
    """10 спринтеров, у каждого ровный уровень; чемпионаты РБ в помещении 2019–2026 в феврале."""
    region = Region.objects.get(name="Брестская")
    rnd = random.Random(7)
    people = [Athlete.objects.create(last_name=f"Спринтер{i}", first_name="Пётр", sex="M",
                                     birth_date=date(2000, 1, 1 + i), region=region) for i in range(10)]
    recs = []
    for y in range(2019, 2027):
        for i, a in enumerate(people):
            level = 6.70 + i * 0.04
            recs.append(_rec(a, f"{y}-01-15", round(level + rnd.uniform(0, 0.06), 2)))
            recs.append(_rec(a, f"{y}-01-25", round(level + rnd.uniform(0, 0.06), 2)))
        finals = sorted((round(6.70 + i * 0.04 + rnd.uniform(-0.03, 0.05), 2), i) for i in range(10))
        for p, (t, i) in enumerate(finals, 1):
            recs.append(_rec(people[i], f"{y}-02-15", t, "Чемпионат Республики Беларусь в помещении", "финал", p))
    load(recs)
    return people


def test_load_finds_championships(champs):
    _, found, _ = cf.load()
    assert [c.year for c in found] == list(range(2019, 2027))
    assert len(found[0].results) == 10 and sorted(found[0].places.values())[:3] == [1, 2, 3]


def test_backtest_on_stable_field(champs):
    hist, found, disc = cf.load()
    acc = cf.backtest(found, hist, {c: d.lower_is_better for c, d in disc.items()}, [2024, 2025, 2026], sims=500,
                      min_cell=5)
    assert acc["events"] == 3
    assert acc["medals"] >= 2                     # уровни ровные — медалисты в основном угадываются
    assert acc["brier"] < 0.25


def test_tab_past_and_future(admin_client, champs):
    url = reverse("analytics:progress")
    r = admin_client.get(url, {"tab": "champ_forecast", "ev": "run-60", "sex": "M", "year": 2026})
    body = r.content.decode()
    assert r.status_code == 200 and "Прогноз чемпионата РБ в помещении 2026" in body and "Факт" in body
    assert "Спринтер0" in body and "Индекс сенсации" in body
    r = admin_client.get(url, {"tab": "champ_forecast", "ev": "run-60", "sex": "M"})
    assert r.status_code == 200 and "Прогноз чемпионата РБ в помещении" in r.content.decode()


def test_title_names():
    feb = date(2023, 2, 10)
    assert cf.is_title('Открытый Чемпионат Беларуси по легкой атлетике в помещении на призы газеты "Спортивная панорама"', feb, "")
    assert cf.is_title("ЧЕМПИОНАТ РЕСПУБЛИКИ БЕЛАРУСЬ ПО ЛЕГКОЙ АТЛЕТИКЕ-2017", feb, "")
    assert not cf.is_title("Чемпионат и Первенство Республики Беларусь по многоборьям", feb, "")
    assert not cf.is_title("Открытый чемпионат г. Минска по лёгкой атлетике в помещении", feb, "")
    assert not cf.is_title("Чемпионат Республики Беларусь", date(2023, 7, 10), "")       # летний
    assert cf.is_title("Belarus Indoor Championships, Mogilyov (i)", feb, "WA")
    assert not cf.is_title("Belarus U20 Indoor Championships, Mogilyov (i)", feb, "WA")
    assert not cf.is_title("Belarus Indoor Combined Events Championships, Gomel (i)", feb, "WA")


def test_dna_is_not_championship():
    feb = date(2023, 2, 10)
    assert not cf.is_title("Соревнования по программе DNA в рамках Открытого Чемпионата Республики Беларусь по легкой атлетике в помещении", feb, "")
