import pytest

from apps.accounts.services.regions import split_affiliation


@pytest.mark.parametrize(
    "value, expected",
    [
        ("Брестская", ("Брестская", None)),
        ("Гродненская-г.Минск", ("Гродненская", "г.Минск")),
        ("г.Минск-Витебская ", ("г.Минск", "Витебская")),
        ("г. Минск", ("г.Минск", None)),
        ("Минская ", ("Минская", None)),
    ],
)
def test_split_affiliation(value, expected):
    assert split_affiliation(value) == expected


def test_split_affiliation_rejects_three_regions():
    with pytest.raises(ValueError):
        split_affiliation("Брестская-Минская-г.Минск")
