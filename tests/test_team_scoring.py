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

from django.urls import reverse
from django.utils import timezone  # noqa: E402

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

    comp.events.update(results_official_at=timezone.now())   # публике видны только утверждённые виды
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


# --- выбор системы подсчёта ---------------------------------------------------------------


def test_places_system_lowest_sum_wins_with_penalties():
    a, b = [("А", D(1))], [("Б", D(1))]
    s = Scoring(system="places")
    last = 10
    assert base_points(Result(1, 1, 4, event_last=last, teams=a), s) == 4
    assert base_points(Result(1, 1, None, status="DNS", event_last=last, teams=a), s) == 15   # последнее место + 5
    assert base_points(Result(1, 1, None, status="DNF", event_last=last, teams=a), s) == 12   # последнее место + 2
    assert base_points(Result(1, 1, 3, relay=True, event_last=6, teams=a), s) == 5            # эстафета 1, 3, 5...
    assert base_points(Result(1, 1, 1, participation="l", event_last=last, teams=a), s) == 0  # только «к»
    results = [Result(1, 1, 1, event_last=last, teams=a), Result(2, 2, 2, event_last=last, teams=a),
               Result(3, 1, 3, event_last=last, teams=b), Result(4, 2, None, status="DNS", event_last=last, teams=b)]
    totals = score(results, s)
    assert [(t.team, t.total) for t in totals] == [("А", D(3)), ("Б", D(3 + 15))]   # меньше очков лучше
    best_one = score(results, Scoring(system="places", best_n=1))
    assert {t.team: t.total for t in best_one} == {"А": D(1), "Б": D(3)}            # берётся наименьшее


def test_custom_table_and_table_systems():
    team = [("Брест", D(1))]
    custom = Scoring(system="custom", custom_points=[10, 8, 6, 5])
    assert [base_points(Result(1, 1, p, teams=team), custom) for p in (1, 2, 4, 5)] == [10, 8, 5, 0]
    assert base_points(Result(1, 1, 1, rank="МС", teams=team), custom) == 10           # коэффициентов нет
    assert base_points(Result(1, 1, 1, teams=team), Scoring(system="table2")) == 7
    assert base_points(Result(1, 1, 1, rank="МС", teams=team), Scoring(system="table1")) == 12


def test_settings_form_validates_custom_table_and_standings_use_system(admin_client, comp):
    from apps.competitions.manage_views import CompetitionForm

    base = {"name": "X", "city": "Y", "start_date": "2027-01-01", "end_date": "2027-01-01",
            "entries_deadline": "2026-12-01 00:00", "season": "outdoor", "level": comp.level, "team_limit": 3,
            "max_team_disciplines": 2, "max_team_relays": 1, "affiliation_mode": "region", "team_scoring": "on"}
    assert "scoring_custom" in CompetitionForm({**base, "scoring_system": "custom", "scoring_custom": "5,9,1"}, instance=comp).errors
    assert "scoring_custom" in CompetitionForm({**base, "scoring_system": "custom", "scoring_custom": ""}, instance=comp).errors
    ok = CompetitionForm({**base, "scoring_system": "custom", "scoring_custom": "10, 8; 6"}, instance=comp)
    assert ok.is_valid() and ok.cleaned_data["scoring_custom"] == "10,8,6"
    assert CompetitionForm({**base, "scoring_system": "places"}, instance=comp).is_valid()

    comp.refresh_from_db()  # проверки формы меняют объект в памяти (флажок «командный зачёт» не передан)
    run60, items = _enter_times(admin_client, comp)
    comp.scoring_system = "places"
    comp.save()
    totals, _ = standings.standings(comp)
    # по местам: у всех 11 бегунов места 1-11, сумма всех команд 66, лучшая команда с наименьшей суммой
    assert sum(t.total for t in totals) == D(66) and totals[0].total <= totals[-1].total
    comp.events.update(results_official_at=timezone.now())   # публике видны только утверждённые виды
    page = admin_client.get(reverse("competitions:detail", args=[comp.pk]), {"tab": "team"}).content.decode()
    assert "По местам" in page
    comp.scoring_system, comp.scoring_custom = "custom", "5,4,3,2,1"
    comp.save()
    assert sum(t.total for t in standings.standings(comp)[0]) == D(15)


def test_form_without_team_scoring_ignores_missing_team_fields_and_page_has_toggle(admin_client, comp):
    from apps.competitions.manage_views import CompetitionForm

    comp.refresh_from_db()
    base = {"name": "X", "city": "Y", "start_date": "2027-01-01", "end_date": "2027-01-01",
            "entries_deadline": "2026-12-01 00:00", "season": "outdoor", "level": comp.level,
            "affiliation_mode": "region"}
    # зачёт выключен, поля зачёта и лимитов не пришли (отключены на странице): форма верна, настройки сохраняются
    form = CompetitionForm(base, instance=comp)
    assert form.is_valid(), form.errors
    assert form.cleaned_data["scoring_system"] == comp.scoring_system and form.cleaned_data["team_limit"] == comp.team_limit
    # зачёт включён, но своей таблицы нет: ошибка только при системе «своя»
    on = CompetitionForm({**base, "team_scoring": "on", "scoring_system": "custom"}, instance=comp)
    assert not on.is_valid() and "scoring_custom" in on.errors
    page = admin_client.get(reverse("competitions:manage_edit", args=[comp.pk])).content.decode()
    assert "team_scoring" in page and "is-off" in page and "scoring_custom" in page


def test_settings_image_blocks_describe_sizes(admin_client, comp):
    page = admin_client.get(reverse("competitions:manage_edit", args=[comp.pk])).content.decode()
    for text in ("1200 × 675 px", "650 × 215 px", "55 × 18 мм", "2200 × 280 px", "до 22 мм"):
        assert text in page
    assert page.count('type="file"') >= 5 and 'class="imgfield"' in page      # три блока картинок и два файла документов


def test_settings_page_grouped_by_sections(admin_client, comp):
    """Настройки соревнования по разделам в порядке работы, с оглавлением и быстрой настройкой по типу."""
    page = admin_client.get(reverse("competitions:manage_edit", args=[comp.pk])).content.decode()
    titles = ["Основное", "Участники и заявки", "Команды и командный зачёт", "Протоколы и номера", "Онлайн и Lynx",
              "Страница соревнования"]
    positions = [page.index(f"<h2>{t}</h2>") for t in titles]
    assert positions == sorted(positions)
    for anchor in ("set-main", "set-entries", "set-team", "set-protocol", "set-live", "set-page"):
        assert f'href="#{anchor}"' in page and f'id="{anchor}"' in page
    assert 'data-preset="champ"' in page and 'data-preset="dyussh"' in page and 'data-preset="open"' in page
    # каждое поле формы на странице ровно один раз
    for name in ("team_scoring", "school_teams", "license_blocks", "lynx_live", "file_code", "affiliation_mode"):
        assert page.count(f'name="{name}"') == 1, name
    # у секретаря те же разделы зачёта и протоколов, без полей администратора и без пустых подписей
    reg = admin_client.get(reverse("competitions:regulation", args=[comp.pk])).content.decode()
    assert "Команды и командный зачёт" in reg and "Протоколы и номера" in reg
    assert 'name="license_blocks"' not in reg and 'data-preset="open"' not in reg and "Заявку блокирует" not in reg


def test_record_mark_is_removed_when_result_is_corrected(admin_client, comp):
    """Опечатка оператора (рекорд), потом исправление: отметка NR снимается; ручная отметка секретаря остаётся."""
    from apps.athletes.models import NationalRecord
    from apps.athletes.services.records import CATEGORY_FOR_AGE
    from apps.protocols.services.results_apply import recompute_event

    run60, items = _enter_times(admin_client, comp)
    NationalRecord.objects.create(category=CATEGORY_FOR_AGE[run60.age_group.category], sex=run60.sex,
                                  discipline=run60.discipline, source_name="60 м", result="7.05", value=D("7.05"))
    recompute_event(run60)
    first, second = (HeatEntry.objects.get(pk=i.pk) for i in items[:2])
    assert first.record and not second.record                     # 7.00 лучше рекорда 7.05
    first.result_value = D("7.60")
    first.save()
    second.record_manual = True
    second.save()
    recompute_event(run60)
    first.refresh_from_db(); second.refresh_from_db()
    assert not first.record and second.record


def test_team_places_like_chrb_protocols():
    """Места для очков (протоколы ЧРБ): личники пропускаются, равные делят место и следующий идёт сразу за ними,
    сошедший финалист занимает место после финалистов, не попавшие в финал — дальше."""
    from types import SimpleNamespace as NS

    from apps.protocols.models import Heat
    from apps.scoring.services.standings import team_places

    F, H = Heat.Round.FINAL, Heat.Round.HEATS

    def item(pk, rnd, place, status=""):
        return NS(pk=pk, heat=NS(round=rnd), place=place, status=status)

    items = [item(1, F, 1), item(2, F, 2), item(3, F, 3), item(4, F, 3), item(5, F, None, "DNF"),
             item(6, H, 10), item(7, H, 11), item(8, H, None, "DQ")]
    assert team_places(items) == {1: 1, 2: 2, 3: 3, 4: 3, 6: 5, 7: 6}
    # один круг: сход в конце, места подряд
    single = [item(1, F, 1), item(2, F, 3), item(3, F, None, "DNF")]
    assert team_places(single) == {1: 1, 2: 2}


def test_relay_ranks_and_min_rank_like_chrb_indoor():
    """ЧРБ в помещении 2026: «Витебская2» 3.33,08 — 2 разряд, при минимальном 1 разряде очков нет. Эстафета без
    норм разрядов (например, шведская) очки получает без проверки разряда."""
    from datetime import date

    from apps.scoring.services import ranks

    assert ranks.event_key("relay-4x400-sh", "relay", 1600, True) == "4х400"
    assert ranks.rank_for("4х400", "M", "SEN", D("201.84"), date(2026, 2, 20)) == "1"
    assert ranks.rank_for("4х400", "M", "SEN", D("213.08"), date(2026, 2, 20)) == "2"
    scoring = Scoring(min_rank="1")
    ranked = Result(athlete_id=1, event_id=1, place=8, rank="2", relay=True, relay_ranked=True, teams=[("В", D(1))])
    assert base_points(ranked, scoring) == 0
    other = Result(athlete_id=1, event_id=1, place=8, rank="", relay=True, teams=[("В", D(1))])
    assert base_points(other, scoring) == 1


def test_team_matrix_on_results_page_and_pdf_sheet(admin_client, comp):
    """Командные результаты (команды × виды) на вкладке «Результаты» и в зачёте: только утверждённые виды."""
    _enter_times(admin_client, comp)
    comp.team_scoring = True
    comp.save()
    m = standings.team_matrix(comp, official_only=False)
    assert m["columns"] and m["rows"]
    row = m["rows"][0]
    assert row["total"] == sum(sum(c) for c in row["cells"]) and row["count"] == sum(len(c) for c in row["cells"])
    assert standings.team_matrix(comp, official_only=True)["rows"] == []      # пока ничего не утверждено
    comp.events.update(results_official_at=timezone.now())
    page = admin_client.get(reverse("competitions:detail", args=[comp.pk]) + "?tab=results").content.decode()
    assert "Командные результаты" in page and "Кол. зачётов" in page
    page = admin_client.get(reverse("competitions:detail", args=[comp.pk]) + "?tab=team").content.decode()
    assert "Командные результаты" in page
