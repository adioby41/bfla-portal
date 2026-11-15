"""Ввод результатов секретарём: бег, прыжок в длину, высота, статусы, итоговый протокол."""

from decimal import Decimal as D

from django.urls import reverse

from apps.protocols.models import HeatEntry
from apps.protocols.services import results_apply
from tests.test_start_lists import comp  # noqa: F401


def _entries(event):
    return list(HeatEntry.objects.filter(heat__event=event).order_by("heat__number", "position"))


def test_track_entry_places_wind_and_statuses(admin_client, comp):
    comp.season = "outdoor"  # на стадионе есть ветер; в манеже его нет
    comp.save()
    admin_client.post(reverse("protocols:build", args=[comp.pk]))
    run60 = comp.events.get(discipline__code="run-60")
    items = _entries(run60)
    heat1 = [i for i in items if i.heat.number == 1]
    data = {f"wind-h{heat1[0].heat_id}": "+2,4"}
    data[f"time-{heat1[0].pk}"] = "6.912"
    data[f"time-{heat1[1].pk}"] = "6,85"
    data[f"react-{heat1[1].pk}"] = "0.091"
    data[f"time-{heat1[2].pk}"] = "7.01"
    data[f"status-{heat1[3].pk}"] = "DQ"
    data[f"snote-{heat1[3].pk}"] = "TR 16.8"
    assert admin_client.post(reverse("protocols:results", args=[run60.pk]), data).status_code == 302

    for i in items:
        i.refresh_from_db()
    assert (heat1[1].place, heat1[0].place, heat1[2].place) == (1, 2, 3)
    assert heat1[0].result == "6.92*" and heat1[1].result == "6.85*"  # округление вверх, ветер +2,4 → «*»
    assert heat1[0].wind == D("2.4")
    assert heat1[3].result == "DQ" and heat1[3].place is None and heat1[3].status_note == "TR 16.8"

    page = admin_client.get(reverse("protocols:results", args=[run60.pk])).content.decode()
    assert "фальстарт" in page and "6.85" in page


def test_long_jump_best_attempt_and_tie(admin_client, comp):
    comp.season = "outdoor"  # на стадионе есть ветер; в манеже его нет
    comp.save()
    admin_client.post(reverse("protocols:build", args=[comp.pk]))
    lj = comp.events.get(discipline__code="long-jump")
    items = _entries(lj)
    a, b, c = items[:3]
    data = {
        f"m-{a.pk}-1": "7,00", f"m-{a.pk}-2": "6,80", f"w-{a.pk}-1": "+2.3",
        f"m-{b.pk}-1": "7.00", f"m-{b.pk}-2": "6.90",
        f"m-{c.pk}-1": "X", f"m-{c.pk}-2": "6.50",
    }
    admin_client.post(reverse("protocols:results", args=[lj.pk]), data)
    for i in (a, b, c):
        i.refresh_from_db()
    assert (b.place, a.place, c.place) == (1, 2, 3)  # равенство 7.00 по следующей попытке
    assert a.result == "7.00*" and a.wind == D("2.3")  # ветер больше +2.0
    assert b.result == "7.00"


def test_high_jump_cells_and_heights():
    assert results_apply.clean_heights("1,95 1.86 1.86 x") == ["1.86", "1.95"]
    assert results_apply.normalize_cell("хxО-") == "XXO-"
    assert results_apply.parse_mark("7,65") == D("7.65") and results_apply.parse_mark("Х") is None


def test_high_jump_entry(admin_client, comp):
    from datetime import datetime

    from django.utils import timezone

    from apps.competitions.models import CompetitionEvent, Discipline
    from apps.protocols.models import Heat

    hj = CompetitionEvent.objects.create(
        competition=comp, discipline=Discipline.objects.get(code="high-jump"), age_group=comp.age_groups.first(),
        sex="M", start_at=datetime(2027, 1, 14, 12, 0, tzinfo=timezone.get_current_timezone()))
    admin_client.post(reverse("protocols:build", args=[comp.pk]))
    # заявок на высоту нет: создаём поток вручную из участников бега
    run_items = HeatEntry.objects.filter(heat__event__discipline__code="run-60")[:2]
    heat = Heat.objects.create(event=hj, round=Heat.Round.FINAL, number=1)
    a, b = [HeatEntry.objects.create(heat=heat, entry_row=i.entry_row, athlete=i.athlete, position=n)
            for n, i in enumerate(run_items, 1)]
    data = {"heights": "1.86 1.91", f"h-{a.pk}-1.86": "O", f"h-{a.pk}-1.91": "XO",
            f"h-{b.pk}-1.86": "XO", f"h-{b.pk}-1.91": "XXX"}
    response = admin_client.post(reverse("protocols:results", args=[hj.pk]), data)
    assert "heights=1.86+1.91" in response.url
    for i in (a, b):
        i.refresh_from_db()
    assert (a.result, a.place, b.result, b.place) == ("1.91", 1, "1.86", 2)
    # ошибочная высота стирается из поля — клетки и колонка убираются
    admin_client.post(reverse("protocols:results", args=[hj.pk]),
                      {"heights": "1.91", f"h-{a.pk}-1.91": "XO", f"h-{b.pk}-1.91": "XXX"})
    a.refresh_from_db()
    assert "1.86" not in a.attempts and a.attempts["1.91"] == "XO"
    page = admin_client.get(reverse("protocols:results", args=[hj.pk])).content.decode()
    assert 'name="h-{a.pk}-1.86"'.format(a=a) not in page and 'name="h-{a.pk}-1.91"'.format(a=a) in page
    admin_client.post(reverse("protocols:results", args=[hj.pk]), data)  # вернуть обе высоты для остального теста
    page = admin_client.get(response.url).content.decode()
    assert "1.91" in page and 'name="h-' in page
    assert 'name="jo-' not in page                                        # первое место не делят: колонки нет
    # оба взяли 1.91 одинаково: первое место делят, секретарь вводит перепрыжку
    data.update({f"h-{b.pk}-1.91": "XO", f"h-{b.pk}-1.86": "O"})
    admin_client.post(reverse("protocols:results", args=[hj.pk]), data)
    for i in (a, b):
        i.refresh_from_db()
    assert (a.place, b.place) == (1, 1)
    page = admin_client.get(response.url).content.decode()
    assert f'name="jo-{a.pk}"' in page and "Перепрыжка" in page
    data.update({f"jo-{a.pk}": "1,96 х 1.94 х 1.92X", f"jo-{b.pk}": "1.96X 1.94 О"})
    admin_client.post(reverse("protocols:results", args=[hj.pk]), data)
    for i in (a, b):
        i.refresh_from_db()
    assert (b.place, b.result, b.jump_off) == (1, "1.94", "1.96X 1.94O")  # взятая в перепрыжке высота идёт в результат
    assert (a.place, a.result, a.jump_off) == (2, "1.91", "1.96X 1.94X 1.92X")
    assert b.jump_off_text == "1.96 X, 1.94 O"


def test_jump_off_ranking():
    from decimal import Decimal as D

    from apps.protocols.services import results as rules

    rec = lambda cells: rules.HeightRecord({D(h): c for h, c in cells.items()})  # noqa: E731
    items = [("a", rec({"2.00": "O", "2.05": "XXX"})), ("b", rec({"2.00": "O", "2.05": "XXX"})),
             ("c", rec({"2.00": "XO"})), ("d", rec({"2.00": "XO"})), ("e", rec({"2.00": "XXX"}))]
    places = lambda offs=None: {r.key: r.place for r in rules.rank_vertical(items, offs)}  # noqa: E731
    assert places() == {"a": 1, "b": 1, "c": 3, "d": 3, "e": None}
    offs = {"a": rules.parse_jump_off("2.05X 2.03X"), "b": rules.parse_jump_off("2.05X 2.03O")}
    assert places(offs) == {"b": 1, "a": 2, "c": 3, "d": 3, "e": None}     # третье место перепрыжкой не решается
    same = {"a": rules.parse_jump_off("2.05X"), "b": rules.parse_jump_off("2.05X")}
    assert places(same)["a"] == places(same)["b"] == 1                     # перепрыжка не закончена
    assert rules.parse_jump_off("2,10 Х 2.08о мусор") == [(D("2.10"), False), (D("2.08"), True)]


def test_results_pdf_shows_places(admin_client, comp):
    admin_client.post(reverse("protocols:build", args=[comp.pk]))
    run60 = comp.events.get(discipline__code="run-60")
    first = _entries(run60)[0]
    admin_client.post(reverse("protocols:results", args=[run60.pk]), {f"time-{first.pk}": "6.80"})
    response = admin_client.get(reverse("protocols:event_results_pdf", args=[run60.pk]))
    assert response.status_code == 200
    if response["Content-Type"] != "application/pdf":
        assert "6.80" in response.content.decode()


def test_results_closed_for_representative(client, comp):
    from django.contrib.auth import get_user_model

    from apps.accounts.models import Organization, Profile

    user = get_user_model().objects.create_user("rep", password="x-test-123")
    Profile.objects.create(user=user, organization=Organization.objects.get(name="Брестская область"))
    client.force_login(user)
    run60 = comp.events.get(discipline__code="run-60")
    assert client.get(reverse("protocols:results", args=[run60.pk])).status_code == 403
    assert client.post(reverse("protocols:results", args=[run60.pk]), {}).status_code == 403


def test_manual_timing_rounds_to_tenth_and_wind_up(admin_client, comp):
    comp.season = "outdoor"  # на стадионе есть ветер; в манеже его нет
    comp.save()
    admin_client.post(reverse("protocols:build", args=[comp.pk]))
    run60 = comp.events.get(discipline__code="run-60")
    items = _entries(run60)
    heat1 = [i for i in items if i.heat.number == 1]
    data = {f"wind-h{heat1[0].heat_id}": "+2,03", f"time-{heat1[0].pk}": "6.911", f"hand-h{heat1[0].heat_id}": "on",
            f"time-{heat1[1].pk}": "6.911"}
    admin_client.post(reverse("protocols:results", args=[run60.pk]), data)
    a, b = HeatEntry.objects.get(pk=heat1[0].pk), HeatEntry.objects.get(pk=heat1[1].pk)
    assert a.manual and a.result == "7.0*" and b.manual and b.result == "7.0*"          # р/х на весь забег
    assert a.wind == D("2.1")
    page = admin_client.get(reverse("protocols:results", args=[run60.pk])).content.decode()
    assert 'value="7.0"' in page and "Обозначения (Правила World Athletics)" in page   # звёздочка не попадает в поле ввода


def test_indoor_has_no_wind_anywhere(admin_client, comp):
    """Манеж: ни ветра в беге, ни ветра в прыжках, ни «*» за ветер."""
    assert comp.season == "indoor" and comp.is_indoor
    admin_client.post(reverse("protocols:build", args=[comp.pk]))
    run60 = comp.events.get(discipline__code="run-60")
    first = _entries(run60)[0]
    admin_client.post(reverse("protocols:results", args=[run60.pk]),
                      {f"wind-h{first.heat_id}": "+3,0", f"time-{first.pk}": "6.9"})
    first.refresh_from_db()
    assert first.wind is None and first.result == "6.90"
    page = admin_client.get(reverse("protocols:results", args=[run60.pk])).content.decode()
    assert "wind-h" not in page and "Ветер больше" not in page
    lj = comp.events.get(discipline__code="long-jump")
    jumper = _entries(lj)[0]
    admin_client.post(reverse("protocols:results", args=[lj.pk]), {f"m-{jumper.pk}-1": "7,50", f"w-{jumper.pk}-1": "+3,5"})
    jumper.refresh_from_db()
    assert jumper.wind is None and jumper.result == "7.50"
    assert 'placeholder="ветер"' not in admin_client.get(reverse("protocols:results", args=[lj.pk])).content.decode()
