"""Отбор на ЧМ-2027 и ОИ-2028: порог рейтинга, очки за место, форма, розыгрыш (норматив ∪ рейтинг), ≤3 от страны,
дефицит календаря, вкладка, конструктор календаря и выгрузки."""

from datetime import date

import numpy as np
import pytest
from django.urls import reverse

from apps.analytics import qualify as q
from tests.test_analytics_olympics import sprinters  # noqa: F401  (фикстура)


def test_cutoff_skips_banned_and_caps_three_per_country():
    ranking = [("USA", 1400), ("USA", 1390), ("RUS", 1385), ("USA", 1380), ("USA", 1370), ("KEN", 1360),
               ("BLR", 1350), ("JAM", 1340)]
    c = q.cutoff(ranking, 4)
    # USA 1400, 1390, 1380 (четвёртый американец и RUS/BLR не в счёт), KEN 1360 — четвёртое место
    assert c["mu"] == 1360 and not c["extrapolated"] and c["sigma"] >= 10
    longer = q.cutoff([("C%d" % i, 1300 - i) for i in range(50)], 80)
    # прямая не дальше четверти списка: место 62, а не 80; неопределённость шире
    assert longer["extrapolated"] and longer["mu"] == pytest.approx(1300 - 61, abs=1) and longer["sigma"] >= 25


def test_placing_tables_and_categories():
    assert q.placing_points("run-100", "B", 1) == 70 and q.placing_points("run-100", "F", 3) == 4
    assert q.placing_points("run-100", "F", 4) == 0 and q.placing_points("run-5000", "C", 2) == 28
    assert q.placing_points("combined-10", "A", 1) == 56 and q.placing_points("javelin", "GL", 13) == 0
    assert q.category("national", False, True, False) == "B" and q.category(None, True, True, False) == "D"
    assert q.category("intl", False, False, False) == "C" and q.category("national", False, False, False) == "E"
    assert q.category("city", False, False, True) == "C" and q.category("city", False, False, False) == "F"
    assert q.k_of("run-100") == 5 and q.k_of("run-10000") == 2 and q.k_of("steeple-3000") == 3


def test_points_tables_match_scoring_service():
    from apps.scoring.services.wa import points
    tab = q.table("M", "run-100")
    assert q.to_points(tab, [10.00, 10.31], True).tolist() == [points("M", "run-100", 10.00),
                                                                points("M", "run-100", 10.31)]
    tab = q.table("F", "hammer")
    assert q.to_points(tab, [74.0], False)[0] == points("F", "hammer", 74.0)
    assert abs(q.to_value(tab, points("F", "hammer", 74.0), False) - 74.0) < 0.3


def test_form_ewma_and_shrinkage():
    now = date(2026, 12, 1)
    f1 = q.form([(date(2026, 6, 4), 1100.0)], now, "throws")
    assert f1["sigma"] == pytest.approx(q.SIGMA0["throws"])    # один старт — типичный разброс группы
    many = [(date(2026, 6, 1 + i), 1100.0 + (i % 2) * 2) for i in range(30)]
    assert q.form(many, now, "throws")["sigma"] < 15             # много ровных стартов — свой малый разброс
    f2 = q.form([(date(2025, 1, 1), 1000.0), (date(2026, 11, 1), 1100.0)], now, "throws")
    assert f2["mu"] > 1080                                       # свежий старт весит больше старого
    assert f2["peak"] >= f2["mu"]


def _ev(cut=1150.0, std=1200.0, k=3):
    return {"code": "javelin", "sex": "M", "target": "og28", "lower": False, "tab": q.table("M", "javelin"),
            "std_pts": std, "cut_mu": cut, "cut_sigma": 10.0, "k": k}


def _ath(i, mu, sigma=15.0):
    return {"id": i, "form": {"mu": mu, "peak": mu, "sigma": sigma, "n": 10}, "changes": [], "places": {"B": [1]},
            "past": []}


def test_simulate_standard_or_ranking():
    z = np.random.default_rng(0).standard_normal(4000)
    strong = q.simulate(_ath(1, 1250), _ev(), {"B": 1, "C": 4}, z, 4000)
    assert strong["std"].mean() > 0.95 and strong["qual"].mean() > 0.95
    # ровно на пороге рейтинга, норматив далеко: только рейтинг, около половины
    mid = q.simulate(_ath(2, 1150, 5), _ev(cut=1150 + 30, std=1400), {"C": 6}, z, 4000)
    assert mid["std"].mean() == 0 and 0.05 < mid["rank"].mean() < 0.95
    # меньше K стартов — в рейтинг не попадает
    few = q.simulate(_ath(3, 1300), _ev(std=1500, k=5), {"F": 2}, z, 4000)
    assert few["rank"].mean() == 0 and np.isnan(few["score"]).all()
    # F не даёт норматив, C даёт
    f_only = q.simulate(_ath(4, 1250), _ev(), {"F": 6}, z, 4000)
    c_only = q.simulate(_ath(4, 1250), _ev(), q.open_calendar({"F": 6}), z, 4000)
    assert f_only["std"].mean() == 0 and c_only["std"].mean() > 0.9


def test_cap_three_per_country_standard_first():
    z = np.random.default_rng(1).standard_normal(2000)
    res = {i: q.simulate(_ath(i, 1200 + i), _ev(cut=1100, std=1203.5), {"B": 1, "C": 5}, z, 2000) for i in range(5)}
    sel = q.cap(res)
    assert sum(sel.values()) == pytest.approx(3.0)
    assert sel[4] > sel[0]


def test_calendar_from_last_year_and_inactive():
    now = date(2026, 12, 9)
    st = [(date(2026, 6, 1), 70.0, "B", 1), (date(2026, 7, 1), 70.0, "F", 2), (date(2026, 8, 1), 70.0, "F", 1),
          (date(2025, 6, 1), 70.0, "C", 5)]
    assert q.calendar_of(st, now, 1.0) == {"B": 1, "F": 2}
    assert q.calendar_of(st, now, 1.5) == {"B": 2, "F": 3}
    assert q.calendar_of([(date(2025, 6, 1), 70.0, "B", 1)], now, 1.0) == {}


def test_zones_and_skeleton():
    assert q.zone(0.8)[0] == "green" and q.zone(0.5)[0] == "bubble" and q.zone(0.2)[0] == "reserve"
    assert q.zone(0.05)[0] == "out" and q.zone(None)[0] == "out"
    assert q.skeleton("Гуптор") == q.skeleton("Huptar")
    assert q.skeleton("Шалонько") == q.skeleton("Shalonka")
    assert q.skeleton("Данилов") == q.skeleton("Danilau")


def test_rankings_file_has_all_events():
    rk = q.load_rankings()
    for t in q.TARGETS.values():
        for code, (m, w, _quota) in t["events"].items():
            for sex, std in (("M", m), ("F", w)):
                if std is not None:
                    assert len(rk[(code, sex)]["list"]) >= 90, (code, sex)


def test_qualify_tab_detail_and_exports(admin_client, sprinters, monkeypatch):  # noqa: F811
    monkeypatch.setattr(q, "today", lambda: date(2026, 12, 9))
    data = q.build("wch27", date(2026, 12, 9), sims=1000)
    ev = next(e for e in data["events"] if e["code"] == "run-100" and e["sex"] == "M")
    assert ev["quota"] == 48 and ev["cut_mu"] > 1100 and ev["k"] == 5
    row = next(r for r in data["rows"] if r["athlete"] == sprinters[0].pk)
    assert 0 <= row["p_sel"] <= row["p_qual"] <= 1 and row["zone"] in ("green", "bubble", "reserve", "out")
    assert row["calendar"] and row["mu"] > 0 and row["inp"]["changes"]

    url = reverse("analytics:progress")
    r = admin_client.get(url, {"tab": "olympics", "target": "wch27", "zone": "all"})
    body = r.content.decode()
    assert r.status_code == 200 and "Отбор на ЧМ 2027" in body and "Спринтер0" in body and "Теневой расчёт" in body
    assert "Как считается" in body and "Порог — очки рейтинга" not in body   # подвкладка «Кандидаты»
    r = admin_client.get(url, {"tab": "olympics", "target": "wch27", "view": "events"})
    assert "Порог — очки рейтинга" in r.content.decode() and "Скачать" not in r.content.decode()
    r = admin_client.get(url, {"tab": "olympics", "target": "wch27", "view": "how"})
    assert "Дефицит календаря" in r.content.decode()
    # сортировка по фамилии: в обе стороны
    asc = admin_client.get(url, {"tab": "olympics", "target": "wch27", "zone": "all", "sort": "name", "dir": "asc"})
    desc = admin_client.get(url, {"tab": "olympics", "target": "wch27", "zone": "all", "sort": "name", "dir": "desc"})
    a_body, d_body = asc.content.decode(), desc.content.decode()
    assert a_body.index("Спринтер0 ") < a_body.index("Спринтер9 ") and d_body.index("Спринтер9 ") < d_body.index("Спринтер0 ")
    assert "Спортсмен ↑" in a_body
    for key in ("ev", "sel", "zone", "std", "rank", "open", "now", "form", "best", "cal"):
        assert admin_client.get(url, {"tab": "olympics", "target": "wch27", "sort": key}).status_code == 200
    a = sprinters[0].pk
    r = admin_client.get(url, {"tab": "olympics", "target": "wch27", "a": a, "ev": "run-100", "sex": "M",
                               "cal_C": 6, "cal_B": 1})
    body = r.content.decode()
    assert "Конструктор календаря" in body and "свой календарь" in body and "d-qual" in body
    r = admin_client.get(url, {"tab": "olympics", "target": "wch27", "fmt": "xlsx", "zone": "all"})
    assert r.status_code == 200 and r.content[:2] == b"PK"
    r = admin_client.get(url, {"tab": "olympics", "target": "wch27", "fmt": "csv", "zone": "all"})
    assert "Дефицит календаря" in b"".join(r.streaming_content).decode()
    r = admin_client.get(url, {"tab": "olympics", "target": "wch27", "fmt": "json", "zone": "all"})
    js = r.json()
    assert js["athletes"] and "inp" not in js["athletes"][0] and "validation" in js
    r = admin_client.get(url, {"tab": "olympics", "target": "wch27", "fmt": "pdf", "ev": "run-100"})
    assert r.status_code == 200 and r.content[:4] == b"%PDF"
