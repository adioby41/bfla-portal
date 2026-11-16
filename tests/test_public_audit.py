"""Ошибки, найденные при проверке публичного сайта: мусор в адресе не роняет страницу, счётчик команд считает людей,
фотофиниш открыт зрителям, Финал А и Финал Б не сводятся по времени, «Фамилия Имя» не распадается на двух тренеров."""

from decimal import Decimal as D

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.accounts.params import int_param, year_param
from apps.athletes.services.coaches import split_coaches
from apps.live.services import board
from apps.protocols.models import HeatEntry
from tests.test_start_lists import comp  # noqa: F401


@pytest.mark.parametrize("value, expected", [
    ("2005", 2005), (" 7 ", 7), ("", None), (None, None), ("abc", None), ("²", None), ("-1", None), ("0", None),
    ("99999999999999999999999", None),
])
def test_int_param(value, expected):
    assert int_param(value) == expected


def test_year_param_bounds():
    assert year_param("2010") == 2010 and year_param("0") is None and year_param("99999") is None


@pytest.mark.parametrize("url", [
    "/athletes/?from=99999", "/athletes/?to=0", "/athletes/?from=%C2%B2", "/athletes/?region=%C2%B2",
    "/athletes/?region=99999999999999999999999", "/athletes/?from=2000&to=2010&region=1&sex=M&q=ив",
    "/?month=%C2%B2", "/?month=99", "/?tab=past&year=%C2%B2", "/?tab=past&year=99999", "/?tab=past&year=2026",
    "/coaches/?q=аз",
])
def test_odd_filters_do_not_break_pages(db, client, url):
    assert client.get(url).status_code == 200


@pytest.mark.parametrize("url", ["/athletes/?q=%00", "/coaches/?q=%00", "/?city=%00", "/athletes/?q=a%00b&sex=M"])
def test_null_byte_is_bad_request(db, client, url):
    assert client.get(url).status_code == 400


def test_null_byte_in_form_is_bad_request(db, client):
    response = client.post("/login/", "username=a%00&password=b", content_type="application/x-www-form-urlencoded")
    assert response.status_code == 400


def test_pages_vary_on_htmx_header(db, client):
    assert "HX-Request" in client.get("/").headers["Vary"]


def test_team_counters_count_people_not_rows(db, client, comp):
    comp.published = True
    comp.save()
    page = client.get(reverse("competitions:detail", args=[comp.pk])).content.decode()
    # 11 человек: в Витебской 6 (у троих по два вида), в Брестской 5 (у двоих по два вида)
    assert 'Витебская область · <span class="mono">6</span>' in page
    assert 'Брестская область · <span class="mono">5</span>' in page


def test_photofinish_and_foul_photos_are_public(db, client, settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path
    for folder in ("photofinish", "fouls", "documents"):
        (tmp_path / folder).mkdir()
        (tmp_path / folder / "x.png").write_bytes(b"png")
    assert client.get("/media/photofinish/x.png").status_code == 200
    assert client.get("/media/fouls/x.png").status_code == 200
    assert client.get("/media/documents/x.png").status_code == 403      # документы по-прежнему закрыты


def _named_finals(admin_client, comp):
    """Два забега 60 м как Финал А и Финал Б; в Финале Б время лучше."""
    admin_client.post(reverse("protocols:build", args=[comp.pk]))
    event = comp.events.get(discipline__code="run-60")
    heat_a, heat_b = event.heats.order_by("number")
    heat_a.name, heat_b.name = "Финал А", "Финал Б"
    heat_a.save()
    heat_b.save()
    place = 0
    for heat, base in ((heat_a, D("7.50")), (heat_b, D("7.00"))):
        for n, item in enumerate(heat.entries.order_by("position")):
            place += 1
            item.result_value = base + D(n) / 100
            item.result = f"{item.result_value:.2f}"
            item.place = place
            item.save()
    event.results_official_at = timezone.now()
    event.save()
    return event, heat_a, heat_b


def test_final_a_and_b_are_not_merged_by_time(db, admin_client, client, comp):
    comp.published = True
    comp.start_published_at = timezone.now()
    comp.save()
    event, heat_a, heat_b = _named_finals(admin_client, comp)
    rounds = board.event_view(event)["rounds"]
    assert all(not r["summary"] for r in rounds)                         # сводной по времени нет
    leaders = board.round_leaders(event, heat_a.round)
    assert [r["place"] for r in leaders] == [1, 2, 3]
    winners = set(HeatEntry.objects.filter(heat=heat_a, place__lte=3).values_list("athlete_id", flat=True))
    assert {r["athlete_id"] for r in leaders} == winners                 # тройка из Финала А, хотя в Б время лучше
    page = client.get(reverse("lynx:online_event", args=[comp.pk, event.pk])).content.decode()
    assert "Сводная по всем забегам" not in page


def test_plain_heats_keep_summary_by_time(db, admin_client, comp):
    admin_client.post(reverse("protocols:build", args=[comp.pk]))
    event = comp.events.get(discipline__code="run-60")
    for n, item in enumerate(HeatEntry.objects.filter(heat__event=event)):
        item.result_value = D("7.00") + D(n) / 100
        item.result = f"{item.result_value:.2f}"
        item.place = n + 1
        item.save()
    event.results_official_at = timezone.now()
    event.save()
    summary = board.event_view(event)["rounds"][0]["summary"]
    assert len(summary) == 11 and summary[0]["overall"] == 1


@pytest.mark.parametrize("text, expected", [
    ("Старинская, Хаткевич Борис", [("Старинская", "", ""), ("Хаткевич", "Борис", "")]),
    ("Журавлев О. Борисович", [("Журавлев", "О", "Борисович")]),
    ("Чурило А.Викторович, Волчаник", [("Чурило", "А", "Викторович"), ("Волчаник", "", "")]),
    ("Петров Ян Викторович", [("Петров", "Ян", "Викторович")]),
    ("Сидоров Лев Кузьмич", [("Сидоров", "Лев", "Кузьмич")]),
    # фамилия на -ич с собственными инициалами остаётся отдельным тренером
    ("Лустач Т. Якубович А.Г.", [("Лустач", "Т", ""), ("Якубович", "А", "Г")]),
    ("Лустач Т.Л. Якубович", [("Лустач", "Т", "Л"), ("Якубович", "", "")]),
    ("Сокол Мингазет", [("Сокол", "", ""), ("Мингазет", "", "")]),
])
def test_split_coaches_names_without_patronymic(text, expected):
    assert split_coaches(text) == expected
