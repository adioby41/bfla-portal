import pytest
from django.urls import reverse


@pytest.mark.django_db
def test_home_lists_competitions(client):
    response = client.get(reverse("competitions:home"))
    assert response.status_code == 200
    html = response.content.decode()
    assert "БФЛА" in html
    assert "Чемпионат и первенство Республики Беларусь в помещении" in html


def test_all_apps_installed(settings):
    for app in ["accounts", "athletes", "competitions", "entries", "protocols", "scoring", "lynx", "live"]:
        assert f"apps.{app}" in settings.INSTALLED_APPS
