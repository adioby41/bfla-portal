from datetime import date

import pytest

from apps.athletes.services.documents import document_valid_on, expires_soon


@pytest.mark.parametrize(
    "issued, until, on, expected",
    [
        (date(2026, 1, 1), date(2026, 12, 31), date(2027, 1, 16), False),  # просрочен на дату старта
        (date(2026, 1, 1), date(2027, 1, 16), date(2027, 1, 16), True),  # последний день включительно
        (date(2026, 1, 1), date(2027, 1, 15), date(2027, 1, 16), False),
        (date(2027, 1, 17), date(2028, 1, 16), date(2027, 1, 16), False),  # выдан после старта
        (None, date(2027, 6, 1), date(2027, 1, 16), True),  # дата выдачи неизвестна
    ],
)
def test_document_valid_on(issued, until, on, expected):
    assert document_valid_on(issued, until, on) is expected


def test_expires_soon():
    today = date(2026, 12, 20)
    assert expires_soon(date(2027, 1, 19), today)
    assert not expires_soon(date(2027, 1, 20), today)
    assert not expires_soon(date(2026, 12, 19), today)  # уже просрочен


@pytest.mark.django_db
def test_athlete_valid_document():
    from apps.accounts.models import Region
    from apps.athletes.models import Athlete, AthleteDocument

    athlete = Athlete.objects.create(
        last_name="Иванов", first_name="Иван", sex="M", birth_date=date(2005, 3, 1),
        region=Region.objects.get(name="Брестская"),
    )
    AthleteDocument.objects.create(athlete=athlete, kind="license", valid_until=date(2026, 12, 31))
    AthleteDocument.objects.create(athlete=athlete, kind="license", valid_until=date(2027, 12, 31))
    assert athlete.valid_document("license", date(2027, 1, 16)).valid_until == date(2027, 12, 31)
    assert athlete.valid_document("nada", date(2027, 1, 16)) is None
