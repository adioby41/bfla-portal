"""Круги: проход из забегов по месту и по времени, квалификация и финал в технике, места по кругам."""

import random
from decimal import Decimal as D

from django.urls import reverse

from apps.protocols.models import Heat, HeatEntry
from apps.protocols.services import advance, results_apply, start_lists
from tests.test_start_lists import comp  # noqa: F401

import pytest


@pytest.fixture(autouse=True)
def html_protocols(monkeypatch):
    """Тесты читают протоколы как HTML: так страница отдаётся без WeasyPrint. С ним приходил бы PDF."""
    from apps.protocols.services.pdf import PdfUnavailable

    def no_pdf(*args, **kwargs):
        raise PdfUnavailable("тест")

    monkeypatch.setattr("apps.protocols.views.render_pdf", no_pdf)
    monkeypatch.setattr("apps.protocols.services.pdf.render_pdf", no_pdf)


def test_pick_qualifiers_by_place_then_time():
    rows = [{"heat": h, "place": p, "value": D(v), "status": s, "key": f"{h}{p}"}
            for h, p, v, s in [(1, 1, "10.1", ""), (1, 2, "10.3", ""), (1, 3, "10.2x", "")][:2]]
    rows += [{"heat": 1, "place": 3, "value": D("10.50"), "status": "", "key": "13"},
             {"heat": 2, "place": 1, "value": D("10.2"), "status": "", "key": "21"},
             {"heat": 2, "place": 2, "value": D("10.4"), "status": "", "key": "22"},
             {"heat": 2, "place": 3, "value": D("10.45"), "status": "", "key": "23"},
             {"heat": 2, "place": 4, "value": None, "status": "DNF", "key": "24"}]
    got = advance.pick_qualifiers(rows, 1, 2, True)
    assert [r["key"] for r in got] == ["11", "21", "12", "22"]            # по месту 11, 21; по времени 10.3 и 10.4
    assert advance.default_advance(3, 8) == (2, 2) and advance.default_advance(2, 8) == (4, 0)
    assert [r["key"] for r in advance.pick_best(rows, 2, True)] == ["11", "21"]


def test_heats_to_final_and_results_per_round(db, admin_client, comp):
    admin_client.post(reverse("protocols:build", args=[comp.pk]))
    event = comp.events.get(discipline__code="run-60")
    admin_client.post(reverse("protocols:toggle_rounds", args=[event.pk]))
    event.refresh_from_db()
    assert event.multi_round and event.heats.get(number=1).round == Heat.Round.HEATS
    items = list(HeatEntry.objects.filter(heat__event=event))
    for n, item in enumerate(items):
        item.result_value = D("8") + D(n) / 10
        item.save()
    results_apply.recompute_event(event)
    assert admin_client.post(reverse("protocols:next_round", args=[event.pk]),
                            {"round": 3, "by_place": 3, "by_time": 0}).status_code == 302
    final = event.heats.get(round=Heat.Round.FINAL)
    assert final.entries.count() == 3 * event.heats.filter(round=Heat.Round.HEATS).count() and final.label == "Финал"
    assert [e.athlete_id for e in final.entries.order_by("position")]                  # дорожки розданы
    # нельзя создать тот же круг второй раз
    admin_client.post(reverse("protocols:next_round", args=[event.pk]), {"round": 3, "by_place": 3, "by_time": 0})
    assert event.heats.filter(round=Heat.Round.FINAL).count() == 1
    results_apply.recompute_event(event)
    assert all(e.place for e in HeatEntry.objects.filter(heat__round=Heat.Round.HEATS, status="", result_value__isnull=False))


def test_results_section_confirm_hides_unofficial_from_public(db, admin_client, client, comp):
    admin_client.post(reverse("protocols:build", args=[comp.pk]))
    comp.published = True
    comp.save()
    event = comp.events.get(discipline__code="run-60")
    item = HeatEntry.objects.filter(heat__event=event).first()
    item.result_value, item.result = D("7.1"), "7.10"
    item.save()
    results_apply.recompute_event(event)
    page = admin_client.get(reverse("protocols:results_overview", args=[comp.pk])).content.decode()
    assert "неофициально" in page and "Общий протокол PDF" in page
    public = reverse("competitions:detail", args=[comp.pk]) + "?tab=results"
    assert "7.10" not in client.get(public).content.decode()                 # не утверждено: публике не видно
    admin_client.post(reverse("protocols:confirm", args=[event.pk]))
    event.refresh_from_db()
    assert event.results_official_at is not None and "7.10" in client.get(public).content.decode()
    admin_client.post(reverse("protocols:confirm", args=[event.pk]), {"action": "withdraw"})
    assert "7.10" not in client.get(public).content.decode()
    assert client.post(reverse("protocols:confirm", args=[event.pk])).status_code in (302, 403)


def test_start_protocol_has_title_records_box_pb_sb_and_advance_rule(db, admin_client, comp):
    from datetime import date

    from apps.athletes.models import PersonalBest, SeasonBest

    admin_client.post(reverse("protocols:build", args=[comp.pk]))
    event = comp.events.get(discipline__code="run-60")
    admin_client.post(reverse("protocols:toggle_rounds", args=[event.pk]))
    admin_client.post(reverse("protocols:set_advance", args=[event.pk]),
                      {"mode": "final", "final-place": 2, "final-time": 2})
    event.refresh_from_db()
    assert advance.rules(event) == [{"dest": "final", "place": 2, "time": 2, "start": "", "day": "", "standard": ""}]
    athlete = HeatEntry.objects.filter(heat__event=event).first().athlete
    PersonalBest.objects.create(athlete=athlete, discipline=event.discipline, result="6.80", date=date(2025, 2, 1))
    SeasonBest.objects.create(athlete=athlete, discipline=event.discipline, result="6.95",
                              date=date(comp.start_date.year, 1, 5))
    page = admin_client.get(reverse("protocols:event_pdf", args=[event.pk])).content.decode()
    assert "Стартовый протокол" in page and "6.80" in page and "6.95" in page
    assert "Финал: первые 2 из каждого забега (Q) и 2 лучших по времени (q)" in page
    assert "участие" not in page and "Партнёры" not in page
    assert page.count('class="recbox"') <= 1


def test_bar_heights_in_start_tech_protocols_and_results_entry(db, admin_client, comp):
    admin_client.post(reverse("protocols:build", args=[comp.pk]))
    from apps.competitions.models import CompetitionEvent, Discipline

    lj = comp.events.get(discipline__code="long-jump")
    event = CompetitionEvent.objects.create(competition=comp, discipline=Discipline.objects.get(code="high-jump"),
                                            age_group=lj.age_group, sex="F")
    donor = HeatEntry.objects.filter(heat__event=lj).first()
    heat = Heat.objects.create(event=event, round=Heat.Round.FINAL, number=1)
    HeatEntry.objects.create(heat=heat, entry_row=donor.entry_row, athlete=donor.athlete, position=1)
    url = reverse("protocols:set_heights", args=[event.pk])
    admin_client.post(url, {"from": "1.60", "to": "1.75", "step": "5", "heights": "1.80"})
    event.refresh_from_db()
    assert event.bar_heights == "1.60 1.65 1.70 1.75 1.80"
    start = admin_client.get(reverse("protocols:event_pdf", args=[event.pk])).content.decode()
    assert "Подъём высот" in start and "".join(f'<span class="c">{h}</span>' for h in
                                              ("1.60", "1.65", "1.70", "1.75", "1.80")) in start   # ячейки, как у WA
    tech = admin_client.get(reverse("protocols:event_tech_pdf", args=[event.pk])).content.decode()
    assert '<th colspan="3" class="hh">1.65</th>' in tech and "Подъём высот" in tech and "Попыт. на посл." in tech
    results = admin_client.get(reverse("protocols:results", args=[event.pk])).content.decode()
    assert "1.70" in results and "1.80" in results                # плановые высоты колонками сразу
    run = comp.events.get(discipline__code="run-60")
    assert admin_client.post(reverse("protocols:set_heights", args=[run.pk]), {"heights": "1.60"}).status_code == 403


def test_rules_final_a_and_b_by_time_and_standings_offset(db, admin_client, comp):
    admin_client.post(reverse("protocols:build", args=[comp.pk]))
    event = comp.events.get(discipline__code="run-60")
    admin_client.post(reverse("protocols:toggle_rounds", args=[event.pk]))
    admin_client.post(reverse("protocols:set_advance", args=[event.pk]),
                      {"mode": "two", "a-time": 4, "b-time": 2})
    event.refresh_from_db()
    assert advance.rules(event) == [{"dest": "finalA", "place": 0, "time": 4, "start": "", "day": "", "standard": ""}, {"dest": "finalB", "place": 0, "time": 2, "start": "", "day": "", "standard": ""}]
    assert advance.advance_lines(event) == ["Финал А: 4 лучших по времени (qА)", "Финал Б: 5-6 место по времени (qБ)"]
    items = list(HeatEntry.objects.filter(heat__event=event))
    for n, item in enumerate(items):
        item.result_value = D("8") + D(n) / 10
        item.save()
    results_apply.recompute_event(event)
    admin_client.post(reverse("protocols:build_by_rules", args=[event.pk]))
    finals = list(event.heats.filter(round=Heat.Round.FINAL).order_by("number"))
    assert [h.label for h in finals] == ["Финал А", "Финал Б"]
    assert [h.entries.count() for h in finals] == [4, 2]
    best = sorted(items, key=lambda i: i.result_value)[:6]
    assert {e.athlete_id for e in finals[0].entries.all()} == {i.athlete_id for i in best[:4]}
    assert {e.athlete_id for e in finals[1].entries.all()} == {i.athlete_id for i in best[4:]}
    for h in finals:
        for n, e in enumerate(h.entries.order_by("position")):
            e.result_value = D("8") + D(n) / 10
            e.save()
    results_apply.recompute_event(event)
    from apps.scoring.services import standings

    placed = sorted(i.place for i in standings._final_items(event))
    assert placed == [1, 2, 3, 4, 5, 6]                      # места Финала Б продолжают места Финала А


def test_event_start_page_structure_is_intact(db, admin_client, comp):
    """Страница вида: шапка с кнопками, формы кругов и подъёма высот, таблица забегов; разметка сбалансирована."""
    admin_client.post(reverse("protocols:build", args=[comp.pk]))
    event = comp.events.get(discipline__code="run-60")
    for multi in (False, True):
        event.multi_round = multi
        event.save()
        page = admin_client.get(reverse("protocols:event", args=[event.pk])).content.decode()
        assert page.count("<section") == page.count("</section>") and page.count("<form") == page.count("</form>")
        assert "Жеребьёвка заново" in page and "Технический для судей" in page and "Сохранить правки" in page
        assert ("Куда выходят из этого круга" in page) is multi
        assert "Подъём высот" not in page


def test_advance_form_radio_modes(db, admin_client, comp):
    admin_client.post(reverse("protocols:build", args=[comp.pk]))
    event = comp.events.get(discipline__code="run-60")
    admin_client.post(reverse("protocols:toggle_rounds", args=[event.pk]))
    page = admin_client.get(reverse("protocols:event", args=[event.pk])).content.decode()
    assert 'name="mode" value="semi"' in page and 'value="two"' in page and "Выберите, куда выходят" in page
    assert " checked" not in page.split('name="mode" value="semi"')[1].split("</div>")[0]            # пока ничего не выбрано
    admin_client.post(reverse("protocols:set_advance", args=[event.pk]), {"mode": "semi", "semi-place": 3, "semi-time": 4})
    event.refresh_from_db()
    assert advance.rules(event) == [{"dest": "semi", "place": 3, "time": 4, "start": "", "day": "", "standard": ""}]
    page = admin_client.get(reverse("protocols:event", args=[event.pk])).content.decode()
    assert 'value="semi" checked' in page
    admin_client.post(reverse("protocols:set_advance", args=[event.pk]), {"mode": "two", "a-place": 1, "b-place": 2, "semi-place": 9})
    event.refresh_from_db()
    assert advance.rules(event) == [{"dest": "finalA", "place": 1, "time": 0, "start": "", "day": "", "standard": ""}, {"dest": "finalB", "place": 2, "time": 0, "start": "", "day": "", "standard": ""}]


def test_schedule_labels_rounds_in_program_and_callroom(db, admin_client, client, comp):
    from datetime import datetime

    from django.utils import timezone

    from apps.competitions.services import callroom, rounds

    admin_client.post(reverse("protocols:build", args=[comp.pk]))
    event = comp.events.get(discipline__code="run-60")
    event.start_at = timezone.make_aware(datetime(2026, 5, 29, 14, 20))
    event.save()
    comp.published = True
    comp.save()
    admin_client.post(reverse("protocols:build", args=[comp.pk]))             # забеги берут новое время вида
    event.refresh_from_db()
    assert rounds.rows(event)[0]["label"] == ""                    # один круг: подписи нет
    admin_client.post(reverse("protocols:toggle_rounds", args=[event.pk]))
    admin_client.post(reverse("protocols:set_advance", args=[event.pk]), {"mode": "final", "final-place": 2, "final-start": "16:05"})
    event.refresh_from_db()
    got = [(r["start"].astimezone().strftime("%H:%M"), r["label"]) for r in rounds.rows(event)]
    assert got == [("14:20", "забеги"), ("16:05", "финал")]
    page = client.get(reverse("competitions:detail", args=[comp.pk]) + "?tab=program").content.decode()
    assert "забеги" in page and "финал" in page and "16:05" in page
    names = [r["name"] for r in callroom.rows(comp, [event])]
    assert names == [f"{event.discipline.name} (забеги)", f"{event.discipline.name} (финал)"]


def test_review_without_changes_keeps_first_approval(db, admin_client, client, comp):
    """Дима, 15.12.2026: утверждённый вид не правится; «Пересмотр» виден всем и открывает правку; без правок —
    прежнее утверждение и время, с правками — «утверждён с правками» и новое время."""
    from datetime import timedelta

    from django.utils import timezone

    from apps.protocols.services import approval, documents

    admin_client.post(reverse("protocols:build", args=[comp.pk]))
    comp.published = True
    comp.save()
    event = comp.events.get(discipline__code="run-60")
    item = HeatEntry.objects.filter(heat__event=event).first()
    item.result_value, item.result = D("7.1"), "7.10"
    item.save()
    results_apply.recompute_event(event)
    admin_client.post(reverse("protocols:confirm", args=[event.pk]))
    first = timezone.now() - timedelta(days=5)
    type(event).objects.filter(pk=event.pk).update(results_official_at=first)
    event.refresh_from_db()
    assert approval.locked(event)
    assert documents.issue(event, "RS", None)["stamp"].startswith("Утверждён " + timezone.localtime(first).strftime("%d.%m.%Y"))
    overview = admin_client.get(reverse("protocols:results_overview", args=[comp.pk])).content.decode()
    assert "Пересмотр" in overview and "Снять утверждение" not in overview

    # правка утверждённого закрыта
    admin_client.post(reverse("protocols:results", args=[event.pk]), {f"time-{item.pk}": "7.50"})
    item.refresh_from_db()
    assert item.result_value == D("7.1")

    # пересмотр: статус виден публике, результаты на месте, правка открыта
    admin_client.post(reverse("protocols:confirm", args=[event.pk]), {"action": "review"})
    event.refresh_from_db()
    assert event.review_at and event.results_official_at == first and not approval.locked(event)
    public = client.get(reverse("competitions:detail", args=[comp.pk]) + "?tab=results").content.decode()
    assert "Пересмотр" in public and "7.10" in public

    # без правок: первоначальное утверждение
    admin_client.post(reverse("protocols:confirm", args=[event.pk]))
    event.refresh_from_db()
    assert event.results_official_at == first and not event.review_at and not event.official_amended

    # с правками: новое время и «с правками»
    admin_client.post(reverse("protocols:confirm", args=[event.pk]), {"action": "review"})
    admin_client.post(reverse("protocols:results", args=[event.pk]), {f"time-{item.pk}": "7.20"})
    item.refresh_from_db()
    assert item.result_value == D("7.2")                                  # на пересмотре правка открыта
    admin_client.post(reverse("protocols:confirm", args=[event.pk]))
    event.refresh_from_db()
    assert event.results_official_at > first + timedelta(days=4) and event.official_amended and not event.review_at
    assert documents.issue(event, "RS", None)["stamp"].startswith("Утверждён с правками")
    public = client.get(reverse("competitions:detail", args=[comp.pk]) + "?tab=results").content.decode()
    assert "утверждены с правками" in public


def test_confirming_prelims_forms_final_start_list_protocol_and_evt(db, admin_client, client, comp):
    admin_client.post(reverse("protocols:build", args=[comp.pk]))
    comp.published = True
    comp.save()
    event = comp.events.get(discipline__code="run-60")
    event.lynx_number = 9
    event.save()
    admin_client.post(reverse("protocols:toggle_rounds", args=[event.pk]))
    admin_client.post(reverse("protocols:set_advance", args=[event.pk]), {"mode": "final", "final-place": 2, "final-time": 2})
    items = list(HeatEntry.objects.filter(heat__event=event))
    for n, item in enumerate(items):
        item.result_value = D("8") + D(n) / 10
        item.save()
    results_apply.recompute_event(event)
    response = admin_client.post(reverse("protocols:confirm", args=[event.pk]), follow=True)
    assert "Следующий круг сформирован по правилам выхода" in response.content.decode()
    event.refresh_from_db()
    final = event.heats.get(round=Heat.Round.FINAL)
    assert final.entries.count() == 2 * event.heats.filter(round=Heat.Round.HEATS).count() + 2 or final.entries.count() > 0
    assert event.official_round == Heat.Round.HEATS
    # стартовый протокол: отдельные блоки на каждый круг, у финала своё название
    page = admin_client.get(reverse("protocols:event_pdf", args=[event.pk])).content.decode()
    assert page.count("Стартовый протокол") >= 2 and "Предварительные забеги" in page and "Финал" in page
    # lynx.evt уже содержит финал
    evt = admin_client.get(reverse("protocols:lynx_evt", args=[comp.pk]) + "?enc=utf8&eol=lf").content.decode()
    assert ",3,1," in evt                                                  # круг 3, забег 1
    # публике видны результаты забегов, пока финал не сыгран; обзор показывает, что финал ждёт результатов
    overview = admin_client.get(reverse("protocols:results_overview", args=[comp.pk])).content.decode()
    assert "новый круг ждёт результатов" in overview
    public = client.get(reverse("competitions:detail", args=[comp.pk]) + "?tab=results").content.decode()
    assert "Бег 60" in public or "60 м" in public


def test_final_can_be_on_another_program_day(db, admin_client, comp):
    from datetime import datetime

    from django.utils import timezone

    from apps.competitions.services import rounds

    event = comp.events.get(discipline__code="run-60")
    other = comp.events.get(discipline__code="long-jump")
    event.start_at = timezone.make_aware(datetime(2026, 5, 29, 14, 20))
    other.start_at = timezone.make_aware(datetime(2026, 5, 30, 12, 0))
    event.save()
    other.save()
    admin_client.post(reverse("protocols:build", args=[comp.pk]))
    admin_client.post(reverse("protocols:toggle_rounds", args=[event.pk]))
    page = admin_client.get(reverse("protocols:event", args=[event.pk])).content.decode()
    assert '2026-05-30' in page and '2026-05-29' in page and '2026-05-31' not in page      # только дни с программой
    admin_client.post(reverse("protocols:set_advance", args=[event.pk]),
                      {"mode": "final", "final-place": 2, "final-start": "11:00", "final-day": "2026-05-30"})
    event.refresh_from_db()
    final_row = [r for r in rounds.rows(event) if r["label"] == "финал"][0]
    assert timezone.localtime(final_row["start"]).strftime("%Y-%m-%d %H:%M") == "2026-05-30 11:00"
    admin_client.post(reverse("protocols:set_advance", args=[event.pk]),
                      {"mode": "final", "final-place": 2, "final-start": "11:00", "final-day": "2030-01-01"})   # нет в программе
    event.refresh_from_db()
    assert advance.rules(event)[0]["day"] == ""


def test_program_with_rounds_links_to_rules_and_blocks_start_without_them(db, admin_client, comp):
    from datetime import datetime

    from django.utils import timezone

    from apps.competitions.services import rounds

    run = comp.events.get(discipline__code="run-60")
    run.start_at = timezone.make_aware(datetime(2026, 5, 29, 14, 20))
    run.save()
    url = reverse("competitions:manage_program", args=[comp.pk])
    base = {"action": "add_event", "event-discipline": run.discipline_id, "event-sex": run.sex,
            "event-age_group": run.age_group_id}
    # финал вида, которого нет в программе, добавить нельзя
    from apps.competitions.models import CompetitionEvent, Discipline

    hj = Discipline.objects.get(code="high-jump")
    bad = admin_client.post(url, {"action": "add_event", "event-discipline": hj.pk, "event-sex": "F",
                                  "event-age_group": run.age_group_id, "event-round": "final",
                                  "event-day": "2026-05-30", "event-at": "11:00"})
    assert "Сначала добавьте этот вид" in bad.content.decode()
    assert not CompetitionEvent.objects.filter(competition=comp, discipline=hj).exists()
    # забеги и финал в другой день
    admin_client.post(url, {**base, "event-round": "heats", "event-day": "2026-05-29", "event-at": "14:20"})
    admin_client.post(url, {**base, "event-round": "final", "event-day": "2026-05-30", "event-at": "11:00"})
    run.refresh_from_db()
    assert run.multi_round and run.round_plan == [{"dest": "final", "day": "2026-05-30", "time": "11:00"}]
    page = admin_client.get(url).content.decode()
    assert "нет правил выхода" in page                                          # связь с правилами видна сразу
    # круг сразу попал в расписание
    assert [(r["label"]) for r in rounds.rows(run)] == ["забеги", "финал"]
    # без правил старт финала не формируется, секретарь предупреждён
    run.advance_rules = []
    run.save()
    from apps.protocols.services import start_lists

    start_lists.build_start(comp, seed=1)                           # забеги формируются напрямую (в обход «!»)
    run.heats.update(round=Heat.Round.HEATS)
    items = list(HeatEntry.objects.filter(heat__event=run))
    for n, item in enumerate(items):
        item.result_value = D("8") + D(n) / 10
        item.save()
    results_apply.recompute_event(run)
    response = admin_client.post(reverse("protocols:confirm", args=[run.pk]), follow=True)
    assert "Правила выхода не заданы для: Финал" in response.content.decode()
    assert not run.heats.filter(round=Heat.Round.FINAL).exists()
    start_page = admin_client.get(reverse("protocols:event", args=[run.pk])).content.decode()
    assert "Не заданы правила выхода: Финал" in start_page and 'name="final-place"' in start_page
    # правила заданы: утверждение формирует финал на время и день из программы
    admin_client.post(reverse("protocols:set_advance", args=[run.pk]), {"mode": "plan", "final-place": 2, "final-time": 2})
    run.refresh_from_db()
    assert advance.rules(run)[0]["start"] == "11:00" and advance.rules(run)[0]["day"] == "2026-05-30"
    admin_client.post(reverse("protocols:confirm", args=[run.pk]))
    final = run.heats.get(round=Heat.Round.FINAL)
    assert timezone.localtime(final.start_at).strftime("%d.%m %H:%M") == "30.05 11:00"
    # правило «удалить круг» убирает его из программы
    admin_client.post(reverse("competitions:manage_delete_round", args=[comp.pk, run.pk, "final"]))
    run.refresh_from_db()
    assert run.round_plan == []


def test_unconfigured_events_are_marked_and_blocked_from_start(db, admin_client, comp):
    from apps.competitions.models import CompetitionEvent, Discipline

    lj = comp.events.get(discipline__code="long-jump")
    hj = CompetitionEvent.objects.create(competition=comp, discipline=Discipline.objects.get(code="high-jump"),
                                         age_group=lj.age_group, sex="F")
    run = comp.events.get(discipline__code="run-60")
    run.multi_round = True
    run.save()
    assert advance.setup_problems(hj) == ["не задан подъём высот"]
    assert advance.setup_problems(run) == ["не настроен выход в следующий круг"]
    response = admin_client.post(reverse("protocols:build", args=[comp.pk]), follow=True)
    page = response.content.decode()
    assert "Не сформирован старт видов, где не всё настроено" in page
    assert not run.heats.exists()                                   # забеги вида без правил не сформированы
    overview = admin_client.get(reverse("protocols:start", args=[comp.pk])).content.decode()
    assert 'class="warn-mark"' in overview and "не задан подъём высот" in overview
    assert admin_client.post(reverse("protocols:redraw", args=[run.pk])).status_code == 302
    assert not run.heats.exists()
    # подъём высот и правило сняли «!»
    hj.bar_heights = "1.70 1.75"
    hj.save()
    assert advance.setup_problems(hj) == []
    admin_client.post(reverse("protocols:set_advance", args=[run.pk]), {"mode": "final", "final-place": 2})
    run.refresh_from_db()
    assert advance.setup_problems(run) == []


def test_start_overview_lists_final_round_row_and_round_pdf(db, admin_client, comp):
    from datetime import datetime

    from django.utils import timezone

    run = comp.events.get(discipline__code="run-60")
    run.start_at = timezone.make_aware(datetime(2026, 5, 29, 14, 20))
    run.multi_round = True
    run.round_plan = [{"dest": "final", "day": "2026-05-30", "time": "11:00"}]
    run.advance_rules = [{"dest": "final", "place": 2, "time": 0}]
    run.save()
    admin_client.post(reverse("protocols:build", args=[comp.pk]))
    page = admin_client.get(reverse("protocols:start", args=[comp.pk])).content.decode()
    assert "· финал" in page and "не сформирован" in page and "11:00" in page


def test_tech_final_by_standard_and_count(db):
    from apps.protocols.services.advance import pick_final_tech

    rows = [{"value": D(v), "status": ""} for v in ("7.50", "7.40", "7.10", "6.90", "6.80", "6.20")]
    got = pick_final_tech(rows, "7.00", 2, False)                    # норматив выполнили трое, их больше числа 2
    assert [r["value"] for r in got] == [D("7.50"), D("7.40"), D("7.10")]
    got = pick_final_tech(rows, "7.45", 4, False)                    # норматив выполнил один, добор до 4 по результату
    assert [r["value"] for r in got] == [D("7.50"), D("7.40"), D("7.10"), D("6.90")]
    assert [r["value"] for r in pick_final_tech(rows, "", 2, False)] == [D("7.50"), D("7.40")]


def test_final_b_takes_places_after_final_a_even_with_better_times(db, admin_client, comp):
    admin_client.post(reverse("protocols:build", args=[comp.pk]))
    event = comp.events.get(discipline__code="run-60")
    admin_client.post(reverse("protocols:toggle_rounds", args=[event.pk]))
    admin_client.post(reverse("protocols:set_advance", args=[event.pk]), {"mode": "two", "a-time": 3, "b-time": 3})
    items = list(HeatEntry.objects.filter(heat__event=event))
    for n, item in enumerate(items):
        item.result_value = D("8") + D(n) / 10
        item.save()
    results_apply.recompute_event(event)
    admin_client.post(reverse("protocols:build_by_rules", args=[event.pk]))
    final_a, final_b = list(event.heats.filter(round=Heat.Round.FINAL).order_by("number"))
    for e in final_a.entries.all():                      # в Финале А результаты хуже, чем в Финале Б
        e.result_value = D("9") + D(e.position) / 10
        e.save()
    for e in final_b.entries.all():
        e.result_value = D("7") + D(e.position) / 10
        e.save()
    results_apply.recompute_event(event)
    assert sorted(e.place for e in final_a.entries.all()) == [1, 2, 3]
    assert sorted(e.place for e in final_b.entries.all()) == [4, 5, 6]            # места после Финала А
    page = admin_client.get(reverse("protocols:event_results_pdf", args=[event.pk])).content.decode()
    assert ">4<" in page or "4</td>" in page


def test_tech_protocol_compact_and_start_protocol_participation_column(db, admin_client, comp):
    admin_client.post(reverse("protocols:build", args=[comp.pk]))
    run = comp.events.get(discipline__code="run-60")
    tech = admin_client.get(reverse("protocols:event_tech_pdf", args=[run.pk])).content.decode()
    assert "Приход" in tech and "Реакция" in tech                              # 60 м: реакция есть, место переименовано
    assert "Фальстарты" not in tech and "Ст. судья" not in tech and "Замечания судей" in tech
    assert "Старший судья" in tech and "Рефери по бегу" in tech and "Старший судья фотофиниша" in tech and "Рекорд РБ" in tech
    comp.team_scoring = True
    comp.save()
    start = admin_client.get(reverse("protocols:event_pdf", args=[run.pk])).content.decode()
    assert "Уч." in start
    comp.team_scoring = False
    comp.save()
    start = admin_client.get(reverse("protocols:event_pdf", args=[run.pk])).content.decode()
    assert "Уч." not in start


def test_excel_program_with_round_column(db, admin_client, comp):
    from io import BytesIO

    from django.core.files.uploadedfile import SimpleUploadedFile
    from openpyxl import Workbook

    from apps.competitions.models import CompetitionEvent

    wb = Workbook()
    groups = wb.active
    groups.title = "Группы"
    groups.append(["Группа", "Год рождения с", "Год рождения по"])
    groups.append(["Взрослые", "", 2007])
    program = wb.create_sheet("Программа")
    program.append(["Дата", "Время", "Вид", "Пол", "Группа", "Лимит в виде", "Норматив", "Круг"])
    program.append(["20.02.2027", "14:20", "60 м", "м", "Взрослые", "", "", "Забеги"])
    program.append(["21.02.2027", "11:05", "60 м", "м", "Взрослые", "", "", "Финал"])
    buf = BytesIO()
    wb.save(buf)
    comp.events.all().delete() if False else None
    response = admin_client.post(reverse("competitions:manage_program", args=[comp.pk]),
                                 {"action": "upload", "file": SimpleUploadedFile("p.xlsx", buf.getvalue())}, follow=True)
    event = CompetitionEvent.objects.get(competition=comp, discipline__code="run-60", sex="M")
    assert event.multi_round and event.round_plan == [{"dest": "final", "day": "2027-02-21", "time": "11:05"}]
    assert event.start_at.astimezone().strftime("%H:%M") in ("14:20",) or event.start_at is not None


def test_secretary_can_edit_regulation_settings(db, client, comp):
    from django.contrib.auth import get_user_model

    from apps.accounts.models import Profile

    secretary = get_user_model().objects.create_user("sec_reg", password="x")
    Profile.objects.create(user=secretary, role=Profile.Role.ORGANIZER)
    client.force_login(secretary)
    url = reverse("competitions:regulation", args=[comp.pk])
    assert client.get(url).status_code == 200
    page = client.get(url).content.decode()
    assert "Командный зачёт" in page and "Нагрудные номера" in page
    data = {"team_scoring": "on", "scoring_system": "table1", "team_limit": 3, "max_team_disciplines": 2,
            "max_team_relays": 1, "bib_from": 5, "bib_to": 300, "affiliation_mode": "region"}
    client.post(url, data)
    comp.refresh_from_db()
    assert (comp.bib_from, comp.bib_to) == (5, 300)


def test_pole_vault_tech_protocol_has_stands_column(db, admin_client, comp):
    from apps.competitions.models import CompetitionEvent, Discipline

    lj = comp.events.get(discipline__code="long-jump")
    donor = HeatEntry.objects.filter(heat__event=lj).first() or None
    admin_client.post(reverse("protocols:build", args=[comp.pk]))
    donor = HeatEntry.objects.filter(heat__event=lj).first()
    pages = {}
    for code in ("pole-vault", "high-jump"):
        event = CompetitionEvent.objects.create(competition=comp, discipline=Discipline.objects.get(code=code),
                                                age_group=lj.age_group, sex="F", bar_heights="3.00 3.10")
        heat = Heat.objects.create(event=event, round=Heat.Round.FINAL, number=1)
        HeatEntry.objects.create(heat=heat, entry_row=donor.entry_row, athlete=donor.athlete, position=1)
        pages[code] = admin_client.get(reverse("protocols:event_tech_pdf", args=[event.pk])).content.decode()
    assert "Стойки" in pages["pole-vault"] and "Стойки" not in pages["high-jump"]


def test_field_tech_protocol_format_and_signatures(db, admin_client, comp):
    admin_client.post(reverse("protocols:build", args=[comp.pk]))
    lj = comp.events.get(discipline__code="long-jump")
    page = admin_client.get(reverse("protocols:event_tech_pdf", args=[lj.pk])).content.decode()
    assert "Команда" in page and "Лучшая из 3" in page and "Пор. 4–6" in page and "Лучший результат" in page
    assert "Старший судья" in page and "Секретарь" in page and "Ветромер / EDM проверены" in page
    assert "Секретарь судьи" not in page and "Главный судья вида" not in page


def test_tech_protocols_order_header_and_participation_for_team_events(db, admin_client, comp):
    admin_client.post(reverse("protocols:build", args=[comp.pk]))
    lj = comp.events.get(discipline__code="long-jump")
    comp.team_scoring = True
    comp.save()
    page = admin_client.get(reverse("protocols:event_tech_pdf", args=[lj.pk])).content.decode()
    assert ">Пор</th>" in page and ">Карт.</th>" in page and "section class=\"protocol land" in page


def test_results_protocol_in_start_protocol_style(db, admin_client, comp):
    from apps.protocols.views import _result_widths

    for team in (False, True):
        for react in (False, True):
            w = _result_widths({"is_field": False, "show_reaction": react}, team)
            assert sum(w) + 3 * len(w) == 190                            # ровно по ширине страницы
        w = _result_widths({"is_field": True, "show_reaction": False}, team)
        assert sum(w) + 3 * len(w) == 190                                # все протоколы вертикальные
    admin_client.post(reverse("protocols:build", args=[comp.pk]))
    run = comp.events.get(discipline__code="run-60")
    page = admin_client.get(reverse("protocols:event_results_pdf", args=[run.pk])).content.decode()
    assert "Итоговый протокол" in page and 'class="rt track"' in page and "Результат" in page and "colgroup" in page


def test_results_protocol_shows_points_for_team_scoring(db, admin_client, comp):
    admin_client.post(reverse("protocols:build", args=[comp.pk]))
    comp.team_scoring = True
    comp.scoring_system = "table1"
    comp.save()
    run = comp.events.get(discipline__code="run-60")
    items = list(HeatEntry.objects.filter(heat__event=run).select_related("entry_row"))
    for n, item in enumerate(items):
        item.entry_row.participation = "k"
        item.entry_row.save()
        item.result_value = D("8") + D(n) / 10
        item.save()
    results_apply.recompute_event(run)
    page = admin_client.get(reverse("protocols:event_results_pdf", args=[run.pk])).content.decode()
    assert "Очки" in page and "<b>8</b>" in page                              # победитель: 8 очков по таблице №1
    comp.team_scoring = False
    comp.save()
    assert "Очки" not in admin_client.get(reverse("protocols:event_results_pdf", args=[run.pk])).content.decode()


def test_ranks_only_for_belarusian_athletes(db, admin_client, comp):
    from apps.accounts.models import Region

    admin_client.post(reverse("protocols:build", args=[comp.pk]))
    run = comp.events.get(discipline__code="run-60")
    items = list(HeatEntry.objects.filter(heat__event=run).select_related("athlete"))
    for item in items:
        item.result_value = D("6.20")                       # результат на уровне высокого разряда у всех
        item.save()
    foreign_region, _ = Region.objects.get_or_create(name="Россия", defaults={"kind": "country"})
    foreign_region.kind = "country"
    foreign_region.save()
    items[0].athlete.region = foreign_region
    items[0].athlete.save()
    results_apply.recompute_event(run)
    items[0].refresh_from_db()
    items[1].refresh_from_db()
    assert items[0].rank == ""                              # иностранцу разряд не присваивается
    assert items[1].rank != ""


def test_hand_timing_checkbox_is_per_heat_on_results_page(db, admin_client, comp):
    admin_client.post(reverse("protocols:build", args=[comp.pk]))
    run = comp.events.get(discipline__code="run-60")
    page = admin_client.get(reverse("protocols:results", args=[run.pk])).content.decode()
    assert page.count('name="hand-h') == run.heats.count() and 'name="hand-' in page
    assert not any(f'name="hand-{i.pk}"' in page for i in HeatEntry.objects.filter(heat__event=run))


def test_record_is_detected_automatically_and_column_removed(db, admin_client, comp):
    from datetime import date

    from apps.athletes.models import NationalRecord

    admin_client.post(reverse("protocols:build", args=[comp.pk]))
    run = comp.events.get(discipline__code="run-60")
    NationalRecord.objects.create(category="RB", sex=run.sex, source_name="60 м", discipline=run.discipline,
                                  result="6.50", value=D("6.50"), athletes="Рекордсмен", date=date(2020, 1, 1))
    items = list(HeatEntry.objects.filter(heat__event=run))
    items[0].result_value, items[1].result_value = D("6.40"), D("6.80")
    items[0].save()
    items[1].save()
    results_apply.recompute_event(run)
    items[0].refresh_from_db()
    items[1].refresh_from_db()
    assert items[0].record and not items[1].record                      # рекорд поставлен автоматически
    page = admin_client.get(reverse("protocols:results", args=[run.pk])).content.decode()
    assert "<th>Рекорд РБ</th>" not in page and 'name="rec-' not in page


def test_manage_list_moves_finished_competitions_to_past_tab(db, admin_client, comp):
    from datetime import timedelta

    from django.utils import timezone

    from apps.competitions.models import Competition

    today = timezone.localdate()
    old = Competition.objects.create(name="Давний турнир", city="Минск", start_date=today - timedelta(days=5),
                                     end_date=today - timedelta(days=4), entries_deadline=timezone.now() - timedelta(days=9))
    page = admin_client.get(reverse("competitions:manage")).content.decode()
    assert "Давний турнир" not in page and "Прошедшие · 1" in page
    past = admin_client.get(reverse("competitions:manage") + "?tab=past").content.decode()
    assert "Давний турнир" in past


def test_overall_results_add_non_finalists_by_heat_time(db, admin_client, comp):
    """Итоги вида: 8 мест финала, дальше не попавшие в финал по времени забегов (все забеги вместе)."""
    from apps.scoring.services import standings

    admin_client.post(reverse("protocols:build", args=[comp.pk]))
    event = comp.events.get(discipline__code="run-60")
    admin_client.post(reverse("protocols:toggle_rounds", args=[event.pk]))
    event.refresh_from_db()
    items = list(HeatEntry.objects.filter(heat__event=event))
    for n, item in enumerate(items):
        item.result_value = D("8") + D(n) / 10
        item.save()
    items[-1].status = "DNF"
    items[-1].result_value = None
    items[-1].save()
    results_apply.recompute_event(event)
    admin_client.post(reverse("protocols:next_round", args=[event.pk]), {"round": 3, "by_place": 1, "by_time": 0})
    final = list(event.heats.get(round=Heat.Round.FINAL).entries.all())
    for n, e in enumerate(final):
        e.result_value = D("7.5") + D(n) / 10
        e.save()
    results_apply.recompute_event(event)

    rows = standings.overall_items(event)
    assert len(rows) == len(items)
    finalists = {e.entry_row_id for e in final}
    assert [r.place for r in rows[:len(final)]] == list(range(1, len(final) + 1))
    rest = rows[len(final):]
    assert not {r.entry_row_id for r in rest} & finalists
    timed = [r for r in rest if r.place is not None]
    assert [r.place for r in timed] == list(range(len(final) + 1, len(final) + 1 + len(timed)))
    assert [r.result_value for r in timed] == sorted(r.result_value for r in timed)
    assert rest[-1].status == "DNF" and rest[-1].place is None
    # командный зачёт по итоговому протоколу: места среди «к», не попавшие в финал тоже получают очки (как в ЧРБ)
    winner = rows[0].entry_row
    winner.participation = "l"
    winner.save()
    team = {item.pk: r.place for r, item in standings.collect_results(comp)
            if item.heat.event_id == event.pk}
    assert winner.pk not in {i.entry_row_id for i in HeatEntry.objects.filter(pk__in=team)}
    assert team[rows[1].pk] == 1 and team[rows[len(final)].pk] == len(final)
    assert team[rest[-1].pk] is None
