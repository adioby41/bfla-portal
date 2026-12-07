"""Утверждённые результаты соревнований портала попадают в «Результаты» карточки спортсмена, ЛР и СБ."""

from datetime import date
from decimal import Decimal as D
from types import SimpleNamespace

from django.urls import reverse

from apps.athletes.models import Athlete, PersonalBest, ProtocolResult, SeasonBest
from apps.athletes.services import portal_results
from apps.protocols.models import Heat, HeatEntry
from apps.protocols.services import results_apply
from tests.test_start_lists import comp  # noqa: F401


def _fill_60(event):
    for n, item in enumerate(HeatEntry.objects.filter(heat__event=event).order_by("athlete__last_name")):
        item.result_value = D("7.00") + D(n) / 100
        item.save()
    results_apply.recompute_event(event)


def test_confirm_puts_results_into_card_and_withdraw_removes(db, admin_client, client, comp):
    admin_client.post(reverse("protocols:build", args=[comp.pk]))
    comp.published = True
    comp.save()
    event = comp.events.get(discipline__code="run-60")
    _fill_60(event)
    first = Athlete.objects.get(last_name="Спринтер00")
    HeatEntry.objects.filter(heat__event=event, athlete__last_name="Спринтер10").update(
        status="DNS", result="DNS", result_value=None)
    assert not ProtocolResult.objects.filter(athlete=first).exists()        # не утверждено: в карточке нет

    admin_client.post(reverse("protocols:confirm", args=[event.pk]))
    rows = ProtocolResult.objects.filter(source=portal_results.source_of(event))
    assert rows.count() == 11
    mine = rows.get(athlete=first)
    assert (mine.result, mine.value, mine.place, mine.round, mine.date) == ("7.00", D("7.000"), 1, "", date(2027, 1, 14))
    assert mine.competition == "Тест" and mine.implement == ""
    assert rows.get(athlete__last_name="Спринтер10").result == "DNS"
    assert PersonalBest.objects.get(athlete=first, discipline=event.discipline).result == "7.00"
    assert SeasonBest.objects.get(athlete=first, discipline=event.discipline, season=2027).result == "7.00"
    page = client.get(reverse("athletes:detail", args=[first.pk])).content.decode()
    assert "7.00" in page

    # правка утверждённого вида: карточка тоже
    item = HeatEntry.objects.get(heat__event=event, athlete=first)
    item.result_value = D("6.95")
    item.save()
    event.refresh_from_db()
    results_apply.recompute_event(event)
    assert rows.get(athlete=first).result == "6.95"

    admin_client.post(reverse("protocols:confirm", args=[event.pk]), {"action": "withdraw"})
    assert not ProtocolResult.objects.filter(source=portal_results.source_of(event)).exists()
    assert not PersonalBest.objects.filter(athlete=first, discipline=event.discipline).exists()


def test_rounds_places_and_no_duplicate_with_archive(db, admin_client, comp):
    admin_client.post(reverse("protocols:build", args=[comp.pk]))
    event = comp.events.get(discipline__code="run-60")
    admin_client.post(reverse("protocols:toggle_rounds", args=[event.pk]))
    _fill_60(event)
    admin_client.post(reverse("protocols:confirm", args=[event.pk]))          # забеги утверждены
    event.refresh_from_db()
    rows = ProtocolResult.objects.filter(source=portal_results.source_of(event))
    assert rows.count() == 11 and set(rows.values_list("round", flat=True)) == {"забеги"}

    final = event.heats.filter(round=Heat.Round.FINAL)
    if not final.exists():
        admin_client.post(reverse("protocols:next_round", args=[event.pk]), {"round": 3, "by_place": 3, "by_time": 0})
    finalists = list(HeatEntry.objects.filter(heat__event=event, heat__round=Heat.Round.FINAL).order_by("pk"))
    for n, item in enumerate(finalists):
        item.result_value = D("6.90") + D(n) / 100
        item.save()
    results_apply.recompute_event(event)
    admin_client.post(reverse("protocols:confirm", args=[event.pk]))
    event.refresh_from_db()
    final_rows = rows.filter(round="финал")
    assert final_rows.count() == len(finalists)
    assert sorted(final_rows.values_list("place", flat=True)) == list(range(1, len(finalists) + 1))
    # у забега финалиста места нет; у не попавших в финал — итоговое место после финала
    heat_rows = rows.filter(round="забеги")
    assert not heat_rows.filter(athlete_id__in=[f.athlete_id for f in finalists]).exclude(place=None).exists()
    assert min(heat_rows.exclude(place=None).values_list("place", flat=True)) == len(finalists) + 1

    # тот же старт уже загружен из PDF: строка не дублируется
    other = finalists[0]
    ProtocolResult.objects.filter(source=portal_results.source_of(event), athlete_id=other.athlete_id,
                                  round="финал").update(source="2027__январь__test.pdf")
    stats = portal_results.sync_event(event)
    assert stats["уже есть из другого протокола"] == 1
    assert ProtocolResult.objects.filter(athlete_id=other.athlete_id, round="финал").count() == 1


def test_implement_by_competition_group_not_athlete_age():
    young = SimpleNamespace(sex="F", birth_date=date(2013, 5, 1))
    shot = SimpleNamespace(code="shot-put-sh")
    u18 = SimpleNamespace(discipline=shot, age_group=SimpleNamespace(category="U18"))
    assert portal_results._implement(u18, young, date(2026, 12, 4)) == "ядро 3 кг (U18)"
    sen = SimpleNamespace(discipline=shot, age_group=SimpleNamespace(category="SEN"))
    assert portal_results._implement(sen, young, date(2026, 12, 4)) == ""
    given = SimpleNamespace(discipline=SimpleNamespace(code="javelin"), age_group=SimpleNamespace(category="U18"),
                            implement="600 г")
    boy = SimpleNamespace(sex="M", birth_date=date(2010, 1, 1))
    assert portal_results._implement(given, boy, date(2026, 12, 4)) == "копьё 600 г (U16)"
