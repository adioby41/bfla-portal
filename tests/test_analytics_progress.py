"""Подраздел «Прогресс и отбор»: доступ, все вкладки, кривые, отбор по кривой, сигналы, рейтинг, цель, выгрузка."""

from datetime import date
from decimal import Decimal

import pytest
from django.urls import reverse

from apps.accounts.models import Region
from apps.analytics import progress as p
from apps.analytics.mart import build
from apps.analytics.models import QualifyingStandard
from apps.athletes.models import Athlete, Coach, NotSameAthlete
from apps.athletes.services.protocol_results import load
from apps.competitions.models import Discipline


def _rec(a, day, t, comp="Чемпионат"):
    return {"file": "x.pdf", "comp": comp, "date": day, "code": "run-100", "sex": a.sex, "round": "", "header": "100 м",
            "last": a.last_name, "first": a.first_name, "dob": a.birth_date.isoformat(), "result": f"{t:.2f}", "value": t,
            "wind": "", "place": 1}


@pytest.fixture
def data(db):
    brest, gomel = Region.objects.get(name="Брестская"), Region.objects.get(name="Гомельская")
    recs, youth = [], []
    # шесть юношей 2010 г.р.: 2025 и 2026; у Юного5 большой прирост при слабом результате
    for i in range(6):
        a = Athlete.objects.create(last_name=f"Юный{i}", first_name="Пётр", sex="M", birth_date=date(2010, 3 + i, 10),
                                   region=brest if i < 3 else gomel)
        youth.append(a)
        prev, now = 12.0 + i * 0.2, 11.8 + i * 0.2
        if i == 5:
            prev, now = 13.6, 12.6
        recs += [_rec(a, "2025-06-01", prev), _rec(a, "2026-06-01", now), _rec(a, "2026-07-01", now + 0.1)]
    # ветеран: пик в 25 лет, закончил в 2022
    vet = Athlete.objects.create(last_name="Старый", first_name="Олег", sex="M", birth_date=date(1990, 5, 1), region=brest)
    for y, t in [(2013, 10.9), (2014, 10.7), (2015, 10.5), (2016, 10.6), (2020, 10.8)]:
        recs.append(_rec(vet, f"{y}-06-01", t))
    # резерв, который пропал: был лучшим 2010 г.р. в 2025, в 2026 не стартовал
    gone = Athlete.objects.create(last_name="Пропавший", first_name="Иван", sex="M", birth_date=date(2010, 2, 1), region=gomel)
    recs.append(_rec(gone, "2025-06-02", 11.5))
    load(recs)
    Athlete.objects.create(last_name="Юный0", first_name="Павел", sex="M", birth_date=date(2010, 1, 1), region=brest)
    coach = Coach.objects.create(last_name="Тренеров", first_name="Иван")
    coach.athletes.add(*youth[:3])
    QualifyingStandard.objects.create(name="ЧЕ U18 2027", discipline=Discipline.objects.get(code="run-100"), sex="M",
                                      group="U18", result="11.20", season=2027)
    build()
    return {"youth": youth, "vet": vet, "gone": gone, "coach": coach}


def test_only_federation_admin(client, django_user_model, data):
    assert client.get(reverse("analytics:progress")).status_code == 302
    client.force_login(django_user_model.objects.create_user("x", password="p-12345678"))
    assert client.get(reverse("analytics:progress")).status_code == 403
    assert client.get(reverse("analytics:progress_export")).status_code == 403


@pytest.mark.parametrize("tab", ["data", "curves", "peers", "rae", "signals", "orgs", "goal", "team"])
def test_all_tabs_render(admin_client, data, tab):
    r = admin_client.get(reverse("analytics:progress"), {"tab": tab, "season": 2026, "a": data["youth"][0].pk, "q": "Юный"})
    assert r.status_code == 200


def test_fmt_and_changes():
    assert p.fmt(Decimal("10.5"), "time") == "10.50"
    assert p.fmt(Decimal("112.3"), "time") == "1:52.30"
    assert p.fmt(Decimal("7865"), "time") == "2:11:05.00"
    assert p.fmt(Decimal("7.4"), "distance") == "7.40"
    assert round(p.pct_change(Decimal("12.0"), Decimal("11.4"), True), 1) == 5.0
    assert p.improve(Decimal("10.00"), 1, True) == Decimal("9.9")
    assert p.top_cut(6) == 2 and p.top_cut(3) == 1


def test_curves_and_peak(data):
    d = Discipline.objects.get(code="run-100")
    c = p.curves(d.pk, "M")
    by_age = {r["age"]: r for r in c["rows"]}
    assert set(by_age) == {15, 16}                              # у ветерана по одному сезону в возрасте — меньше 5
    assert by_age[16]["n"] == 6 and by_age[16]["best_text"] == "11.80"
    assert by_age[16]["growth"] is not None and by_age[16]["growth"] > 0
    assert c["peak"]["n"] == 1 and c["peak"]["median"] == 25     # 10.50 в 2015 году, 1990 г.р.


def test_peers_top_share_or_fast_growth(data):
    d = Discipline.objects.get(code="run-100")
    res = p.peers(2026, d.pk, "M")
    names = {r["athlete"].last_name: r for r in res["rows"]}
    assert names["Юный0"]["in_top"] and names["Юный1"]["in_top"]          # 2 из 6 = лучшие 20%
    assert "Юный3" not in names                                         # ни топ, ни рост выше типичного
    assert names["Юный5"]["fast"] and not names["Юный5"]["in_top"]      # поздно раскрывшийся
    every = p.peers(2026, d.pk, "M", only_candidates=False)
    assert len(every["rows"]) == every["total"] == 6


def test_relative_age_and_signals(data):
    rae = p.relative_age(2026)
    assert rae["total"] == 6 and rae["rows"][0]["n"] == 6
    sig = p.signals(2026, today=date(2026, 12, 7))
    flags = {r["athlete"].last_name: r["kinds"] for r in sig["rows"]}
    assert "gone" in flags["Пропавший"]
    assert sig["counts"]["gone"] >= 1


def test_organizations_and_goal(data):
    regions = p.organizations(2026, "region")
    brest = next(r for r in regions if r["name"] == "Брестская")
    assert brest["active"] == 3 and brest["top"] == 3 and brest["growth"] is not None
    coaches = p.organizations(2026, "coach")
    assert coaches[0]["name"].startswith("Тренеров") and coaches[0]["active"] == 3
    goals = p.athlete_goals(data["youth"][0], 2026, today=date(2026, 12, 7))
    row = goals[0]
    assert row["sb"].result == "11.80" and row["place"] == 1 and row["cohort"] == 6
    assert any(g["label"] == "ЧЕ U18 2027" for g in row["gaps"])          # 2010 г.р. в 2027 — U18
    assert row["form"] == "11.85"


def test_duplicates_respect_not_same(data):
    a = data["youth"][0]
    load([_rec(Athlete.objects.get(first_name="Павел"), "2026-06-03", 12.9)])
    dups = p.duplicate_candidates()
    assert dups["total"] == 1
    NotSameAthlete.objects.create(first=a, second=Athlete.objects.get(first_name="Павел"))
    assert p.duplicate_candidates()["total"] == 0


def test_export_csv(admin_client, data):
    r = admin_client.get(reverse("analytics:progress_export"), {"season": 2026})
    body = b"".join(r.streaming_content).decode("utf-8")
    lines = body.strip().splitlines()
    assert lines[0].lstrip("﻿").startswith("ID спортсмена;Фамилия")
    assert len(lines) == 1 + 6 * 2 and "Тренеров Иван" in body


def test_national_team_tab(admin_client, data):
    from apps.athletes.models import NationalTeamEntry

    y0, y1 = data["youth"][0], data["youth"][1]
    NationalTeamEntry.objects.create(athlete=y0, year=2024, section="Сборная команда - резервный состав (постоянный)")
    NationalTeamEntry.objects.create(athlete=y0, year=2025, section="Стажёрский переменный")
    NationalTeamEntry.objects.create(athlete=y0, year=2026, section="НК переменный")
    NationalTeamEntry.objects.create(athlete=data["vet"], year=2026, section="Национальная команда (основной состав)")
    NationalTeamEntry.objects.create(athlete=y1, year=2025, section="Резервный переменный")
    res = p.national_team(2026)
    assert res["years"] == [2024, 2025, 2026] and res["totals"] == [1, 2, 2]
    assert res["flow"][1] == {"year": 2026, "new": 1, "left": 1, "up": 1, "down": 0}
    assert res["pipe"]["start"] == 1 and res["pipe"]["nk"] == 0          # Юный0 впервые в 2024 — это первый год данных
    brest = next(r for r in res["orgs"] if r["name"] == "Брестская")
    assert brest["nk"] == 2 and brest["new_nk"] == 2
    assert [a.last_name for a, _ in res["silent"]] == ["Старый"]           # в составе 2026, но стартов нет
    r = admin_client.get(reverse("analytics:progress"), {"tab": "team", "season": 2026})
    assert r.status_code == 200 and "Путь из резерва" in r.content.decode()
    r = admin_client.get(reverse("analytics:progress"), {"tab": "peers", "season": 2026})
    assert "НК переменный" in r.content.decode()
    r = admin_client.get(reverse("analytics:progress"), {"tab": "goal", "season": 2026, "a": y0.pk})
    assert "2025: Стажёрский переменный" in r.content.decode()


def test_short_squad():
    from apps.analytics.progress import short_squad
    assert short_squad("Национальная команда (основной состав)") == "НК основной"
    assert short_squad("Национальная команда (переменный состав)") == "НК переменный"
    assert short_squad("Сборная команда - стажерский состав (постоянный)") == "Стажёрский постоянный"
    assert short_squad("Сборная команда - резервный состав (переменный)") == "Резервный переменный"
    assert short_squad("Стажёрский переменный") == "Стажёрский переменный"
