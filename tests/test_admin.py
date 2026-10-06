import pytest
from django.urls import reverse


@pytest.mark.django_db
@pytest.mark.parametrize(
    "url",
    ["admin:athletes_athlete_changelist", "admin:athletes_athlete_add", "admin:competitions_discipline_changelist",
     "admin:accounts_region_changelist", "admin:accounts_organization_changelist", "admin:athletes_coach_changelist",
     "admin:athletes_sportsschool_changelist", "admin:athletes_athletedocument_changelist"],
)
def test_admin_pages_open(admin_client, url):
    assert admin_client.get(reverse(url)).status_code == 200


@pytest.mark.django_db
def test_admin_blocks_duplicate_athlete(admin_client):
    from apps.accounts.models import Region
    from apps.athletes.models import Athlete

    region = Region.objects.get(name="Брестская")
    Athlete.objects.create(last_name="Иванов", first_name="Иван", sex="M", birth_date="2005-03-01", region=region)
    data = {"last_name": "иванов", "first_name": "Иван", "sex": "M", "birth_date": "01.03.2005",
            "region": region.pk, "status": "active"}
    for prefix in ["documents", "personalbests", "seasonbests"]:
        data.update({f"{prefix}-TOTAL_FORMS": 0, f"{prefix}-INITIAL_FORMS": 0})
    response = admin_client.post(reverse("admin:athletes_athlete_add"), data)
    assert response.status_code == 200
    assert "Такой спортсмен уже есть" in response.content.decode()
    assert Athlete.objects.count() == 1


@pytest.mark.django_db
def test_admin_action_issues_license_for_next_year(admin_client):
    from datetime import date

    from apps.accounts.models import Region
    from apps.athletes.models import Athlete, AthleteDocument

    region = Region.objects.get(name="Брестская")
    a = Athlete.objects.create(last_name="Иванов", first_name="Иван", sex="M", birth_date="2005-03-01", region=region)
    url = reverse("admin:athletes_athlete_changelist")
    for _ in range(2):  # повторное нажатие не дублирует
        admin_client.post(url, {"action": "license_next_year", "_selected_action": [a.pk]})
    doc = AthleteDocument.objects.get(athlete=a)
    assert (doc.kind, doc.valid_until) == ("license", date(date.today().year + 1, 12, 31))
