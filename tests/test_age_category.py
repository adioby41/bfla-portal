"""Текущая возрастная группа спортсмена: по году рождения и текущему году, взрослым метки нет."""

from datetime import date
from unittest import mock

import pytest
from django.urls import reverse

from apps.accounts.models import Region
from apps.athletes.models import Athlete


def _athlete(year, **kw):
    region = Region.objects.first() or Region.objects.create(name="Брестская", short_name="Br")
    return Athlete.objects.create(last_name=kw.pop("last", "Иванов"), first_name="Иван", sex="M",
                                  birth_date=date(year, 6, 1), region=region, **kw)


@pytest.mark.parametrize("born, expected", [
    (2014, "U14"), (2013, "U14"), (2012, "U16"), (2011, "U16"), (2010, "U18"), (2009, "U18"),
    (2008, "U20"), (2007, "U20"), (2006, "U23"), (2004, "U23"), (2003, ""), (1990, ""),
])
def test_category_by_birth_year_in_2026(db, born, expected):
    with mock.patch("django.utils.timezone.localdate", return_value=date(2026, 12, 31)):
        assert _athlete(born).age_category == expected


def test_category_changes_on_january_first(db):
    a = _athlete(2010)
    with mock.patch("django.utils.timezone.localdate", return_value=date(2026, 12, 31)):
        assert a.age_category == "U18"
    with mock.patch("django.utils.timezone.localdate", return_value=date(2027, 1, 1)):
        assert a.age_category == "U18"
    b = _athlete(2009, last="Петров")
    with mock.patch("django.utils.timezone.localdate", return_value=date(2027, 1, 1)):
        assert b.age_category == "U20"           # в 2027 ему 18: перешёл из U18 в U20


def test_guest_without_year_has_no_category(db):
    guest = _athlete(1900, status=Athlete.Status.GUEST)
    assert guest.age_category == ""


def test_card_and_registry_show_category(db, client):
    young = _athlete(date.today().year - 16, last="Юный")
    adult = _athlete(1990, last="Взрослый")
    card = client.get(reverse("athletes:detail", args=[young.pk])).content.decode()
    assert '<span class="age-tag" title="Возрастная группа в этом году">U18</span>' in card
    assert "age-tag" not in client.get(reverse("athletes:detail", args=[adult.pk])).content.decode()
    assert ">U18</span>" in client.get(reverse("athletes:registry")).content.decode()
