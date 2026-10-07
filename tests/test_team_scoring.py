"""Командный зачёт: таблицы очков, коэффициенты, двойная принадлежность, N лучших, равенство. Эталон: чемпионат РБ 2026."""

import json
from decimal import Decimal as D
from pathlib import Path

from apps.scoring.services.team import Result, Scoring, base_points, score

FIXTURES = Path(__file__).parent / "fixtures"


def _teams(affiliation: str):
    """«Гродненская-г.Минск»: первая команда с коэффициентом 1, вторая 0,5."""
    first, *second = affiliation.split("-", 1) if "г.Минск" not in affiliation or "-" not in affiliation else \
        [affiliation.split("-")[0], affiliation.split("-")[1]]
    return [(first, D(1))] + ([(second[0], D("0.5"))] if second else [])


def test_100m_men_points_match_protocol_including_dual_affiliation():
    expected = json.loads((FIXTURES / "expected_100m_men_2026.json").read_text(encoding="utf-8"))["final"]
    results = [Result(athlete_id=row["bib"], event_id=1, place=row["place"], rank=row["rank"],
                      teams=_teams(row["affiliation"])) for row in expected]
    for row, result in zip(expected, results):
        assert base_points(result, Scoring()) == D(str(row["points"])), row["name"]
    totals = {t.team: t.total for t in score(results, Scoring())}
    assert totals["Гродненская"] == D("9") and totals["г.Минск"] == D("4.5") + D("3")  # 9 для первой, 4,5 для второй


def test_long_jump_men_points_match_protocol():
    expected = json.loads((FIXTURES / "expected_long_jump_men_2026.json").read_text(encoding="utf-8"))["scored_top8"]
    results = [Result(athlete_id=row["bib"], event_id=2, place=row["place"], rank=row["rank"],
                      teams=_teams(row["affiliation"])) for row in expected]
    for row, result in zip(expected, results):
        assert base_points(result, Scoring()) == D(str(row["points"])), row["name"]


def test_table_two_has_no_rank_coefficients_and_seven_places():
    r = Result(1, 1, 1, rank="МСМК", teams=[("Брест", D(1))])
    assert base_points(r, Scoring(table=2)) == 7
    assert base_points(r, Scoring(table=1)) == 16  # 8 × 2 за МСМК
    assert base_points(Result(1, 1, 8, teams=[("Брест", D(1))]), Scoring(table=2)) == 0


def test_only_team_participation_scores_and_voided_or_no_place_do_not():
    team = [("Брест", D(1))]
    assert base_points(Result(1, 1, 1, participation="l", teams=team), Scoring()) == 0
    assert base_points(Result(1, 1, 1, participation="vk", teams=team), Scoring()) == 0
    assert base_points(Result(1, 1, None, teams=team), Scoring()) == 0     # DNS, DNF, DQ, NM
    assert base_points(Result(1, 1, 1, voided=True, teams=team), Scoring()) == 0
    assert base_points(Result(1, 1, 9, teams=team), Scoring()) == 0


def test_record_bonus_min_rank_and_combined():
    team = [("Брест", D(1))]
    assert base_points(Result(1, 1, 1, rank="МС", record=True, teams=team), Scoring()) == 24  # 8 × 1,5 + 12
    scoring = Scoring(min_rank="2")
    assert base_points(Result(1, 1, 1, rank="2", teams=team), scoring) == 8
    assert base_points(Result(1, 1, 1, rank="3", teams=team), scoring) == 0   # разряда мало
    assert base_points(Result(1, 1, 1, rank="", teams=team), scoring) == 0
    assert base_points(Result(1, 1, 2, rank="1", combined=True, teams=team), Scoring()) == 14  # 7 × 2
    assert base_points(Result(1, 1, 3, national_relay=True, teams=team), Scoring()) == 4


def test_combined_athlete_does_not_score_elsewhere():
    team = [("Брест", D(1))]
    results = [Result(1, 10, 1, combined=True, teams=team), Result(1, 11, 1, teams=team), Result(2, 11, 2, teams=team)]
    totals = score(results, Scoring())
    assert totals[0].total == 16 + 7  # многоборье 8 × 2 и второй спортсмен в 100 м; первый в 100 м не считается


def test_best_n_plus_relays_and_ties_by_number_of_first_places():
    a, b = [("А", D(1))], [("Б", D(1))]
    results = [
        Result(1, 1, 1, teams=a), Result(2, 2, 5, teams=a), Result(3, 3, 8, teams=a),            # А: 8 + 4 + 1
        Result(4, 4, 2, teams=b), Result(5, 5, 2, teams=b), Result(6, 6, 3, teams=b),            # Б: 7 + 7 + 6
        Result(7, 9, 1, relay=True, teams=a), Result(8, 9, 3, relay=True, teams=b),              # эстафеты 8 и 6
    ]
    all_results = score(results, Scoring())
    assert [(t.team, t.total) for t in all_results] == [("Б", D(26)), ("А", D(21))]
    best = score(results, Scoring(best_n=2, relays=1))
    assert {t.team: t.total for t in best} == {"А": D(8 + 4 + 8), "Б": D(7 + 7 + 6)}   # А: 20, Б: 20
    assert [t.rank for t in best] == [1, 2]            # равны по очкам: у А первое место, у Б нет
    assert best[0].team == "А"
    tie = score([Result(1, 1, 1, teams=a), Result(2, 2, 1, teams=b)], Scoring())
    assert [t.rank for t in tie] == [1, 1]            # полное равенство: одно место


# --- из базы: результаты → командный зачёт -------------------------------------------------

from django.urls import reverse  # noqa: E402

from apps.protocols.models import HeatEntry  # noqa: E402
from apps.scoring.services import standings  # noqa: E402
from tests.test_start_lists import comp  # noqa: F401, E402


def _enter_times(admin_client, comp, extra=None):
    admin_client.post(reverse("protocols:build", args=[comp.pk]))
    run60 = comp.events.get(discipline__code="run-60")
    items = list(HeatEntry.objects.filter(heat__event=run60).select_related("athlete__region").order_by("pk"))
    data = {}
    for i, item in enumerate(items):
        data[f"time-{item.pk}"] = f"{7.00 + i / 10:.2f}"  # 7.00, 7.10, ...: разряда нет, коэффициент 1
    data.update(extra(items) if extra else {})
    for heat in {i.heat_id for i in items}:
        data[f"wind-h{heat}"] = "+0.5"
    admin_client.post(reverse("protocols:results", args=[run60.pk]), data)
    return run60, items


def test_standings_from_results_use_table_one_and_team_participation(admin_client, comp):
    run60, items = _enter_times(admin_client, comp)
    totals, _ = standings.standings(comp)
    assert sum(t.total for t in totals) == D(36)       # 8+7+6+5+4+3+2+1: восемь зачётных мест
    teams = {t.team for t in totals}
    assert teams <= {"Брестская", "Витебская"} and len(teams) == 2
    # победителю 8 очков, он у своей команды
    winner = min(items, key=lambda i: i.pk)  # самое быстрое время у первого по порядку
    first = [t for t in totals if any(s.points == 8 and s.result.athlete_id == winner.athlete_id for s in t.counted)]
    assert len(first) == 1 and first[0].team == winner.athlete.region.name

    page = admin_client.get(reverse("competitions:detail", args=[comp.pk]), {"tab": "team"}).content.decode()
    assert "Командный зачёт" in page and "Таблица № 1" in page and first[0].team in page


def test_standings_record_void_min_rank_and_personal(admin_client, comp):
    def extra(items):
        return {f"rec-{items[0].pk}": "on", f"void-{items[1].pk}": "неявка на награждение"}

    run60, items = _enter_times(admin_client, comp, extra)
    totals, _ = standings.standings(comp)
    # первый: 8 + 12 за рекорд РБ; второй: очки сняты; остальные места 3-8: 6+5+4+3+2+1
    assert sum(t.total for t in totals) == D(20) + D(21)
    comp.scoring_min_rank = "МС"     # нужен МС, а у всех КМС и ниже
    comp.save()
    assert standings.standings(comp)[0] == []
    comp.scoring_min_rank = ""
    comp.team_scoring = False        # в личном соревновании вкладки зачёта нет
    comp.save()
    page = admin_client.get(reverse("competitions:detail", args=[comp.pk])).content.decode()
    assert "tab=team" not in page
