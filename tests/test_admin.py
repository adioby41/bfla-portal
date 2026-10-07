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


def test_admin_action_survives_duplicate_documents_and_repeat(admin_client):
    from datetime import date

    from apps.accounts.models import Region
    from apps.athletes.models import Athlete, AthleteDocument

    region = Region.objects.get(name="Брестская")
    athletes = [Athlete.objects.create(last_name=f"Дубль{i}", first_name="Иван", sex="M", birth_date=date(2000, 1, 1),
                                       region=region) for i in range(3)]
    until = date(date.today().year, 12, 31)
    for _ in range(2):  # дубли в базе: два одинаковых документа
        AthleteDocument.objects.create(athlete=athletes[0], kind="nada", valid_until=until)
    url = reverse("admin:athletes_athlete_changelist")
    data = {"action": "both_this_year", "_selected_action": [a.pk for a in athletes]}
    assert admin_client.post(url, data).status_code == 302
    assert admin_client.post(url, data).status_code == 302  # повторный запуск ничего не ломает
    for athlete in athletes:
        assert athlete.documents.filter(kind="license", valid_until=until).count() == 1
        assert athlete.documents.filter(kind="nada", valid_until=until).count() >= 1
    assert athletes[0].documents.filter(kind="nada", valid_until=until).count() == 2  # дубли не размножаются


def test_admin_list_shows_license_and_antidoping_status(admin_client):
    from datetime import date, timedelta

    from apps.accounts.models import Region
    from apps.athletes.models import Athlete, AthleteDocument

    region = Region.objects.get(name="Брестская")
    ok = Athlete.objects.create(last_name="Годный", first_name="Иван", sex="M", birth_date=date(2000, 1, 1), region=region)
    old = Athlete.objects.create(last_name="Старый", first_name="Иван", sex="M", birth_date=date(2000, 1, 1), region=region)
    none = Athlete.objects.create(last_name="Пустой", first_name="Иван", sex="M", birth_date=date(2000, 1, 1), region=region)
    until = date.today() + timedelta(days=90)
    AthleteDocument.objects.create(athlete=ok, kind="license", valid_until=until)
    AthleteDocument.objects.create(athlete=ok, kind="nada", valid_until=until)
    AthleteDocument.objects.create(athlete=old, kind="nada", valid_until=date.today() - timedelta(days=30))
    page = admin_client.get(reverse("admin:athletes_athlete_changelist")).content.decode()
    assert "антидопинг" in page.lower() and f"до {until:%d.%m.%Y}" in page
    assert "истёк" in page and ">нет<" in page
