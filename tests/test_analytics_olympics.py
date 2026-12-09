"""«Дорога к ОИ 2028»: чистые функции, розыгрыш отбора с лимитом три от страны, вкладка и CSV."""

from datetime import date

import pytest
from django.urls import reverse

from apps.accounts.models import Region
from apps.analytics import forecast as f
from apps.analytics import olympics as o
from apps.athletes.models import Athlete
from apps.athletes.services.protocol_results import load


def test_gap_zone_and_need():
    assert round(o.gap_pct(10.13, 9.93, True), 2) == 2.01          # бег: на 2% медленнее норматива
    assert round(o.gap_pct(77.67, 74.00, False), 2) == -4.96        # молот: уже лучше норматива
    assert round(o.zone_mark(74.00, "throws", False), 2) == 70.67   # зона рейтинга в метаниях — минус 4,5%
    assert round(o.zone_mark(10.00, "sprint", True), 2) == 10.15
    assert o.need_per_year(10.20, 9.996, True, 2) == 1.0            # 2% за 2 сезона — по 1% в год
    assert o.need_per_year(80.0, 78.5, False, 2) == 0.0             # уже есть


def test_status_labels():
    assert o.status(0.4, 0.3, -1.0)[0] == "std"
    assert o.status(0.1, 0.6, 2.0)[0] == "high"
    assert o.status(0.0, 0.25, 3.0)[0] == "mid"
    assert o.status(0.0, 0.01, 9.0)[0] == "far"
    assert o.status(None, None, 3.0)[0] == "none"


def test_simulate_keeps_three_per_country():
    """Пятеро одинаково сильных, все всегда выполняют норматив — проходят только трое, у каждого шанс 60%."""
    cands = [{"id": i, "base": 80.0, "changes": [0.0]} for i in range(5)]
    sim = o.simulate(cands, 78.5, 75.0, False, sims=500)
    assert all(v["p_std"] == 1.0 for v in sim["athletes"].values())
    assert sim["count"] == {3: 1.0}
    total = sum(v["p_sel"] for v in sim["athletes"].values())
    assert round(total, 6) == 3.0


def test_simulate_standard_beats_ranking_zone():
    """Нормативщики проходят первыми: трое с нормативом вытесняют сильного по рейтингу четвёртого."""
    cands = [{"id": i, "base": 79.0, "changes": [0.0]} for i in range(3)]
    cands.append({"id": 9, "base": 77.0, "changes": [0.0]})          # в зоне рейтинга, но не норматив
    cands.append({"id": 10, "base": 77.0, "changes": []})            # нет стартов — без расчёта
    sim = o.simulate(cands, 78.5, 75.0, False, sims=200)
    assert sim["athletes"][9]["p_zone"] == 1.0 and sim["athletes"][9]["p_sel"] == 0.0
    assert sim["athletes"][0]["p_sel"] == 1.0
    assert sim["athletes"][10]["p_sel"] is None


def test_window_cells_take_best_of_next_seasons():
    pts = {2018: f.Point(10.5, "10.50", 3, 5), 2019: f.Point(10.6, "10.60", 3, 5), 2020: f.Point(10.3, "10.30", 3, 5)}
    cells = o.build_window_cells({(1, 1, ""): pts}, {(1, 1): ("sprint", "M", 1998, True)}, 2, 2030)
    # из 2018: лучший из 2019 и 2020 (10.30); из 2019: есть только 2020
    assert cells.data[("sprint",)] == [pytest.approx(f.change(10.5, 10.3, True)), pytest.approx(f.change(10.6, 10.3, True))]


def _rec(a, day, t):
    return {"file": "x.pdf", "comp": "Чемпионат", "date": day, "code": "run-100", "sex": a.sex, "round": "",
            "header": "100 м", "last": a.last_name, "first": a.first_name, "dob": a.birth_date.isoformat(),
            "result": f"{t:.2f}", "value": t, "wind": "", "place": 1}


@pytest.fixture
def sprinters(db, settings):
    brest = Region.objects.get(name="Брестская")
    recs, people = [], []
    for i in range(50):
        a = Athlete.objects.create(last_name=f"Спринтер{i}", first_name="Иван", sex="M",
                                   birth_date=date(2003, 1, 1 + i % 28), region=brest)
        people.append(a)
        t = 10.6 + i * 0.03
        for y in range(2016, 2027):
            recs.append(_rec(a, f"{y}-06-01", t))
            t = round(t * 0.995, 2)
    load(recs)
    return people


def test_olympics_rows_and_tab(admin_client, sprinters, monkeypatch):
    monkeypatch.setattr(o, "base_season", lambda: 2026)
    data = o._olympics.__wrapped__(2026)
    ev = next(e for e in data["events"] if e["code"] == "run-100" and e["sex"] == "M")
    assert ev["std"] == "9.93" and ev["leader_name"].startswith("Спринтер0")
    leader = next(r for r in data["rows"] if r["athlete"] == sprinters[0].pk)
    assert leader["gap"] > 0 and leader["p_sel"] is not None and leader["age"] == 25
    assert leader["typical_year"] is not None and leader["need_year"] > 0
    assert data["calibration"]["n"] > 0

    url = reverse("analytics:progress")
    r = admin_client.get(url, {"tab": "olympics", "mode": "progress", "show": "all"})
    assert r.status_code == 200
    body = r.content.decode()
    assert "Дорога к ОИ 2028" in body and "Спринтер0" in body and "World Athletics" in body
    r = admin_client.get(url, {"tab": "olympics", "mode": "progress", "show": "all", "csv": "1", "ev": "run-100"})
    csv_body = b"".join(r.streaming_content).decode()
    assert "Вероятность отбора" in csv_body and "Спринтер0" in csv_body
