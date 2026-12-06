"""Черновик финала у оператора: по правилам выхода, правка дорожек, запасные из забегов, публикация."""

import random
from decimal import Decimal as D

import pytest
from django.urls import reverse

from apps.live.models import Operator
from apps.protocols.models import Heat, HeatEntry, RoundDraft
from apps.protocols.services import results_apply, round_draft
from tests.test_start_lists import comp  # noqa: F401


def _heats_with_results(admin_client, comp, final_time=6):
    admin_client.post(reverse("protocols:build", args=[comp.pk]))
    event = comp.events.get(discipline__code="run-60")
    admin_client.post(reverse("protocols:toggle_rounds", args=[event.pk]))
    admin_client.post(reverse("protocols:set_advance", args=[event.pk]), {"mode": "final", "final-time": final_time})
    items = list(HeatEntry.objects.filter(heat__event=event).order_by("pk"))
    for n, item in enumerate(items):
        item.result_value = D("7") + D(n) / 10
        item.result = f"{item.result_value:.2f}"
        item.save()
    results_apply.recompute_event(event)
    event.refresh_from_db()
    return event, items


@pytest.fixture(autouse=True)
def senior_by_name(monkeypatch):
    """Главный оператор: поле роли делается отдельной доработкой, здесь главный тот, кого зовут «Финиш»."""
    from apps.live import operator_views

    monkeypatch.setattr(operator_views, "_can_draft",
                        lambda who: who == "secretary" or getattr(who, "name", "") == "Финиш")


def _operator_client(client, comp, event, name="Финиш"):
    op = Operator.objects.create(competition=comp, name=name, pin=Operator.new_pin(comp))
    op.events.add(event)
    client.post(reverse("live:op_login", args=[comp.pk]), {"pin": op.pin})
    return client


def test_check_and_apply_form_pure():
    heats = [{"round": 3, "number": 1, "name": "", "start": "2027-01-14T11:00:00+03:00",
              "lanes": [{"row": 1, "athlete": 11, "pos": 3, "qual": "q"}, {"row": 2, "athlete": 12, "pos": 4, "qual": "q"}]}]
    previous = {1: {"athlete": 11, "status": "", "value": D("7.0"), "name": "А"},
                2: {"athlete": 12, "status": "", "value": D("7.1"), "name": "Б"},
                3: {"athlete": 13, "status": "DNS", "value": None, "name": "В"}}
    errors, notes = round_draft.check(heats, lanes=8, previous=previous)
    assert errors == [] and notes == {}
    # дорожка занята дважды и вне стадиона
    edited = round_draft.apply_form(heats, {"pos-2": "3", "start-1": "11:35"}, lanes=8, previous=previous)
    assert edited[0]["start"].startswith("2027-01-14T11:35")
    errors, _ = round_draft.check(edited, lanes=8, previous=previous)
    assert errors == ["Дорожка 3 в «забег 1» занята дважды: А, Б."]
    errors, _ = round_draft.check(round_draft.apply_form(heats, {"pos-1": "9"}, lanes=8, previous=previous),
                                  lanes=8, previous=previous)
    assert "дорожки 1–8" in errors[0]
    # запасной ставится на первую свободную дорожку, с пометками; убранный уходит
    added = round_draft.apply_form(heats, {"add": "3", "drop-2": "1"}, lanes=8, previous=previous)
    assert [(r["row"], r["pos"]) for r in added[0]["lanes"]] == [(3, 1), (1, 3)]
    _, notes = round_draft.check(added, lanes=8, previous=previous)
    assert notes[3] == ["в прошлом круге DNS", "добавлен вручную, по правилам не проходит"]
    # чужой (не из прошлого круга) не добавляется, исходный список не меняется
    assert round_draft.apply_form(heats, {"add": "99"}, lanes=8, previous=previous) == heats
    assert len(heats[0]["lanes"]) == 2


def test_operator_draft_hidden_then_published(db, admin_client, client, comp):
    event, items = _heats_with_results(admin_client, comp)
    op = _operator_client(client, comp, event)
    page = op.get(reverse("live:op_event", args=[comp.pk, event.pk])).content.decode()
    assert "Сформировать черновик следующего круга" in page
    url = reverse("live:op_final", args=[comp.pk, event.pk])
    assert op.post(url, {"action": "build"}).status_code == 302
    draft = RoundDraft.objects.get(event=event)
    assert draft.round == Heat.Round.FINAL and len(draft.heats[0]["lanes"]) == 6
    assert not event.heats.filter(round=Heat.Round.FINAL).exists()               # на сайте и в Lynx финала нет
    best = sorted(items, key=lambda i: i.result_value)
    assert {r["row"] for r in draft.heats[0]["lanes"]} == {i.entry_row_id for i in best[:6]}
    page = op.get(url).content.decode()
    assert "Опубликовать" in page and "Запасные из прошлого круга" in page
    # секретарь видит, что черновик есть
    assert "Черновик: финал" in admin_client.get(reverse("protocols:event", args=[event.pk])).content.decode()

    # оператор меняет местами двоих, убирает шестого и добавляет седьмого из запаса
    lanes = {r["row"]: r["pos"] for r in draft.heats[0]["lanes"]}
    a, b = best[0].entry_row_id, best[1].entry_row_id
    sixth, seventh = best[5].entry_row_id, best[6].entry_row_id
    form = {"action": "save", f"pos-{a}": lanes[b], f"pos-{b}": lanes[a], f"drop-{sixth}": "1", "add": seventh}
    op.post(url, form)
    draft.refresh_from_db()
    got = {r["row"]: r["pos"] for r in draft.heats[0]["lanes"]}
    assert got[a] == lanes[b] and got[b] == lanes[a] and sixth not in got and seventh in got
    assert "добавлен вручную" in op.get(url).content.decode()

    assert op.post(url, {"action": "publish"}).status_code == 302
    final = event.heats.get(round=Heat.Round.FINAL)
    assert {e.entry_row_id: e.position for e in final.entries.all()} == got
    draft.refresh_from_db()
    assert draft.published_at and draft.published_by == "оператор Финиш"
    assert round_draft.current(event) is None
    # второй раз не публикуется и новый черновик не собирается: круг уже есть
    op.post(url, {"action": "build"})
    assert event.heats.filter(round=Heat.Round.FINAL).count() == 1


def test_publish_blocked_by_errors_and_by_secretary_final(db, admin_client, client, comp):
    event, items = _heats_with_results(admin_client, comp)
    op = _operator_client(client, comp, event)
    url = reverse("live:op_final", args=[comp.pk, event.pk])
    op.post(url, {"action": "build"})
    draft = RoundDraft.objects.get(event=event)
    rows = [r["row"] for r in draft.heats[0]["lanes"]]
    op.post(url, {"action": "publish", f"pos-{rows[0]}": "5", f"pos-{rows[1]}": "5"})
    assert not event.heats.filter(round=Heat.Round.FINAL).exists()               # дорожка 5 дважды
    assert "занята дважды" in op.get(url).content.decode()
    op.post(url, {"action": "build"})                                             # заново по правилам
    admin_client.post(reverse("protocols:build_by_rules", args=[event.pk]))        # секретарь успел сам
    op.post(url, {"action": "publish"})
    assert event.heats.filter(round=Heat.Round.FINAL).count() == 1
    assert RoundDraft.objects.get(event=event).published_at is None


def test_operator_without_event_cannot_open_draft(db, admin_client, client, comp):
    event, _ = _heats_with_results(admin_client, comp)
    lj = comp.events.get(discipline__code="long-jump")
    op = _operator_client(client, comp, lj)
    assert op.get(reverse("live:op_final", args=[comp.pk, event.pk])).status_code == 404
    assert op.post(reverse("live:op_final", args=[comp.pk, event.pk]), {"action": "build"}).status_code == 404
    assert not RoundDraft.objects.exists()


def test_plan_from_rules_matches_build(db, admin_client, comp):
    event, _ = _heats_with_results(admin_client, comp)
    from apps.protocols.services import advance

    plan = advance.plan_from_rules(event, random.Random(5))
    advance.build_from_rules(event, random.Random(5))
    final = event.heats.get(round=Heat.Round.FINAL)
    assert {e.entry_row_id: e.position for e in final.entries.all()} == plan[0]["positions"]


def test_plain_operator_has_no_draft(db, admin_client, client, comp):
    event, _ = _heats_with_results(admin_client, comp)
    op = _operator_client(client, comp, event, name="Сектор")
    assert "черновик" not in op.get(reverse("live:op_event", args=[comp.pk, event.pk])).content.decode().lower()
    assert op.post(reverse("live:op_final", args=[comp.pk, event.pk]), {"action": "build"}).status_code == 404
    assert not RoundDraft.objects.exists()


def test_secretary_can_publish_draft(db, admin_client, comp):
    event, _ = _heats_with_results(admin_client, comp)
    url = reverse("live:op_final", args=[comp.pk, event.pk])
    admin_client.post(url, {"action": "build"})
    admin_client.post(url, {"action": "publish"})
    assert event.heats.get(round=Heat.Round.FINAL).entries.count() == 6
    assert RoundDraft.objects.get(event=event).published_by.startswith("секретарь")


def test_tie_on_last_place_left_out_of_draft(db, admin_client, client, comp):
    """Равенство на 8-м месте (9.21 и 9.21): спорных нет в черновике, оператор ставит одного по жребию."""
    event, items = _heats_with_results(admin_client, comp, final_time=8)
    best = sorted(items, key=lambda i: i.result_value)
    best[8].result_value = best[7].result_value                 # 8-й и 9-й равны
    best[8].save()
    results_apply.recompute_event(event)
    op = _operator_client(client, comp, event)
    url = reverse("live:op_final", args=[comp.pk, event.pk])
    op.post(url, {"action": "build"})
    draft = RoundDraft.objects.get(event=event)
    rows = {r["row"] for r in draft.heats[0]["lanes"]}
    assert len(rows) == 7 and rows == {i.entry_row_id for i in best[:7]}
    assert set(draft.heats[0]["tied"]) == {best[7].entry_row_id, best[8].entry_row_id}
    assert "Равенство на последнем месте" in op.get(url).content.decode()
    op.post(url, {"action": "publish", "add": best[8].entry_row_id})
    final = event.heats.get(round=Heat.Round.FINAL)
    assert final.entries.count() == 8 and final.entries.filter(entry_row_id=best[8].entry_row_id).exists()
