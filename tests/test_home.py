import pytest
from django.urls import reverse


@pytest.mark.django_db
def test_home_lists_competitions(client):
    response = client.get(reverse("competitions:home"))
    assert response.status_code == 200
    html = response.content.decode()
    assert "БФЛА" in html
    assert "Календарь соревнований" in html


def test_all_apps_installed(settings):
    for app in ["accounts", "athletes", "competitions", "entries", "protocols", "scoring", "lynx", "live"]:
        assert f"apps.{app}" in settings.INSTALLED_APPS


@pytest.mark.django_db
def test_age_group_labels():
    from datetime import date, datetime, timezone

    from apps.competitions.models import AgeGroup, Competition

    comp = Competition.objects.create(name="Т", city="Минск", start_date=date(2027, 1, 14), end_date=date(2027, 1, 16),
                                      entries_deadline=datetime(2027, 1, 12, tzinfo=timezone.utc))
    AgeGroup.objects.create(competition=comp, category="SEN", birth_year_to=2007)
    AgeGroup.objects.create(competition=comp, category="U18", birth_year_from=2010, birth_year_to=2011)
    assert comp.age_groups_label() == "U18 (2010-2011), Взрослые"


@pytest.mark.django_db
def test_missing_page_shows_stub_and_redirects(client, settings):
    settings.DEBUG = False
    response = client.get("/net-takoy-stranicy/")
    assert response.status_code == 404
    html = response.content.decode()
    assert "Такой страницы нет" in html and 'http-equiv="refresh"' in html


@pytest.mark.django_db
def test_test_competition_hidden_from_calendar_but_opens_by_link(client):
    """Тестовое соревнование (прогон Lynx) не видно в календаре и в кнопке «Онлайн», но открывается по ссылке."""
    from datetime import date, datetime, timezone

    from apps.accounts.context_processors import online_now
    from apps.competitions.models import Competition

    today = date.today()
    real = Competition.objects.create(name="Настоящий старт", city="Минск", start_date=today, end_date=today,
                                      entries_deadline=datetime(2020, 1, 1, tzinfo=timezone.utc), lynx_live=True)
    test = Competition.objects.create(name="ТЕСТ прогон", city="Минск", start_date=today, end_date=today,
                                      entries_deadline=datetime(2020, 1, 1, tzinfo=timezone.utc), lynx_live=True,
                                      is_test=True)
    html = client.get(reverse("competitions:home")).content.decode()
    assert "Настоящий старт" in html and "ТЕСТ прогон" not in html
    assert test not in online_now()
    assert client.get(reverse("competitions:detail", args=[test.pk])).status_code == 200
    assert real.pk
