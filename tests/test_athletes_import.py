from datetime import date
from pathlib import Path

import pytest

from apps.athletes.services.entries_import import parse_entry_rows, read_entries_sheet, split_latin_name

XLSM = Path(__file__).resolve().parent.parent / "docs/sources/sudeyskiy_excel_chempionat_RB_2026.xlsm"
HEADER = ("Пол", "Вид", "№ участника", "Фамилия, имя", "Name of athlete", "Дата рождения  (полностью)",
          "Область", "Принадлежность", "заявленный результат", None, "участие", "Тренер")


def row(sex, disc, name, lat, born, region, dept="МС", coach=""):
    return (sex, disc, 1, name, lat, born, region, dept, None, None, "к", coach)


def test_rows_merge_by_name_and_birth_date():
    rows = [
        row("м", 100, "Иванов Пётр", "IVANOU Piotr", date(2004, 1, 2), "Брестская"),
        row("м", 200, "Иванов  Пётр", "IVANOU Piotr", date(2004, 1, 2), "Брестская"),
        row("м", "эст", "Иванов Пётр", "IVANOU Piotr", date(2004, 1, 2), "Брестская"),
        row("ж", "длина", "Петрова Анна", "PETROVA Anna", date(2006, 5, 6), "Гродненская-г.Минск", "СК ФПБ"),
    ]
    result = parse_entry_rows(HEADER, rows)
    assert len(result.athletes) == 2
    ivanov, petrova = result.athletes
    assert ivanov.disciplines == ["100", "200"]  # эстафета в основные виды не идёт
    assert (ivanov.last_name_lat, ivanov.first_name_lat) == ("Ivanou", "Piotr")
    assert (petrova.region, petrova.region2, petrova.department) == ("Гродненская", "г.Минск", "СК ФПБ")
    assert result.warnings == []


def test_conflicting_affiliation_takes_most_common_and_warns():
    rows = [
        row("м", 100, "Сидоров Олег", "", date(2001, 1, 1), "г.Минск"),
        row("м", 200, "Сидоров Олег", "", date(2001, 1, 1), "Гродненская-г.Минск"),
        row("м", 400, "Сидоров Олег", "", date(2001, 1, 1), "Гродненская-г.Минск"),
    ]
    result = parse_entry_rows(HEADER, rows)
    assert (result.athletes[0].region, result.athletes[0].region2) == ("Гродненская", "г.Минск")
    assert "разная принадлежность" in result.warnings[0]


def test_row_without_birth_date_is_skipped():
    result = parse_entry_rows(HEADER, [row("м", 100, "Без Даты", "", None, "Брестская")], first_row_number=5)
    assert result.athletes == []
    assert result.warnings[0].startswith("строка 5")


def test_latin_name():
    assert split_latin_name("AUREITSOVICH Uladzislau") == ("Aureitsovich", "Uladzislau")


@pytest.fixture(scope="module")
def excel_result():
    return read_entries_sheet(XLSM)


def test_excel_file_parsed(excel_result):
    athletes = {(a.last_name, a.first_name, a.birth_date): a for a in excel_result.athletes}
    assert len(athletes) == 377
    karpuk = athletes[("Карпук", "Дмитрий", date(1999, 11, 5))]
    assert (karpuk.sex, karpuk.region, karpuk.department) == ("M", "Брестская", "МС")
    assert karpuk.disciplines == ["диск", "ядро"]
    tsiukhai = athletes[("Тюхай", "Валерия", date(2004, 8, 4))]
    assert (tsiukhai.region, tsiukhai.region2) == ("Витебская", "г.Минск")
    assert sum(a.is_foreign for a in athletes.values()) == 19  # Россия 18, Узбекистан 1


@pytest.mark.django_db
def test_import_into_db_is_idempotent(excel_result):
    from apps.accounts.models import Region
    from apps.athletes.models import Athlete
    from apps.athletes.services.athletes_db import import_athletes

    stats = import_athletes(excel_result.athletes)
    assert stats.created == 377
    assert stats.warnings == []

    again = import_athletes(excel_result.athletes)
    assert (again.created, again.updated, again.unchanged) == (0, 0, 377)
    assert Athlete.objects.count() == 377

    tsiukhai = Athlete.objects.get(last_name="Тюхай")
    assert tsiukhai.affiliation == "Витебская-г.Минск"
    foreigner = Athlete.objects.filter(region__kind=Region.Kind.COUNTRY).first()
    assert foreigner.citizenship == foreigner.region
