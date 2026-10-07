"""Загрузка списком через админку: учреждения, тренеры, спортсмены."""

from io import BytesIO

import openpyxl
import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse

from apps.athletes.models import Athlete, Coach, SportsSchool
from apps.athletes.services import bulk_import


def _file(header, rows) -> SimpleUploadedFile:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(header)
    for row in rows:
        ws.append(row)
    buf = BytesIO()
    wb.save(buf)
    return SimpleUploadedFile("list.xlsx", buf.getvalue())


@pytest.mark.django_db
def test_bulk_import_schools_coaches_athletes(admin_client):
    for model in ("sportsschool", "coach", "athlete"):
        assert admin_client.get(reverse(f"admin:athletes_{model}_changelist")).status_code == 200
        assert admin_client.get(reverse(f"admin:athletes_{model}_import")).status_code == 200
        template = admin_client.get(reverse(f"admin:athletes_{model}_import_template"))
        assert openpyxl.load_workbook(BytesIO(template.content)).active["A1"].value

    admin_client.post(reverse("admin:athletes_sportsschool_import"), {"file": _file(bulk_import.SCHOOL_HEADER, [
        ["СДЮШОР №1", "СДЮШОР", "Брестская", "г.Брест"],
        ["РЦОП по легкой атлетике", "РЦОП", "г. Минск", ""],
    ])})
    assert SportsSchool.objects.count() == 2

    admin_client.post(reverse("admin:athletes_coach_import"), {"file": _file(bulk_import.COACH_HEADER, [
        ["Тихон", "Иван", "Григорьевич", "РЦОП по легкой атлетике", "высшая"],
    ])})
    coach = Coach.objects.get(last_name="Тихон")
    assert coach.school.name == "РЦОП по легкой атлетике"

    admin_client.post(reverse("admin:athletes_athlete_import"), {"file": _file(bulk_import.ATHLETE_HEADER, [
        ["Иванов", "Пётр", "", "ivanou", "Piotr", "м", "05.03.2008", "Брестская", "г.Минск", "СДЮШОР №1",
         "Тихон И.Г."],
    ])})
    athlete = Athlete.objects.get(last_name="Иванов")
    assert (athlete.affiliation, athlete.school.name, athlete.last_name_lat) == ("Брестская-г.Минск", "СДЮШОР №1",
                                                                                 "Ivanou")
    assert list(athlete.coaches.all()) == [coach]  # тренер из справочника, а не новый

    # повторная загрузка дополняет, а не дублирует
    admin_client.post(reverse("admin:athletes_athlete_import"), {"file": _file(bulk_import.ATHLETE_HEADER, [
        ["Иванов", "Пётр", "Сергеевич", "", "", "м", "05.03.2008", "Брестская", "", "", ""],
    ])})
    athlete.refresh_from_db()
    assert Athlete.objects.count() == 1 and athlete.middle_name == "Сергеевич"


@pytest.mark.django_db
def test_bulk_import_errors_load_nothing(admin_client):
    page = admin_client.post(reverse("admin:athletes_athlete_import"), {"file": _file(bulk_import.ATHLETE_HEADER, [
        ["Петров", "Олег", "", "", "", "м", "01.01.2000", "Брестская", "", "", ""],
        ["Сидоров", "", "", "", "", "x", "2000", "Луна", "", "ДЮСШ-404", ""],
    ])}).content.decode()
    assert "Строка 3:" in page and "нужны фамилия и имя" in page and "регион «Луна» не найден" in page
    assert "учреждения «ДЮСШ-404» нет в справочнике" in page
    assert Athlete.objects.count() == 0


@pytest.mark.django_db
def test_coach_import_optional_birth_date_column(admin_client):
    from datetime import date

    url = reverse("admin:athletes_coach_import")
    # с необязательной колонкой «Дата рождения»
    admin_client.post(url, {"file": _file(bulk_import.COACH_HEADER_FULL, [
        ["Чурило", "Андрей", "Викторович", "", "", "04.03.1975"],
        ["Кунац", "Леонид", "", "", "", ""],
    ])})
    assert Coach.objects.get(last_name="Чурило").birth_date == date(1975, 3, 4)
    assert Coach.objects.get(last_name="Кунац").birth_date is None
    # повторная загрузка без даты её не стирает; старый файл без колонки тоже принимается
    admin_client.post(url, {"file": _file(bulk_import.COACH_HEADER, [["Чурило", "Андрей", "Викторович", "", "высшая"]])})
    coach = Coach.objects.get(last_name="Чурило")
    assert coach.birth_date == date(1975, 3, 4) and coach.category == "высшая"
    # неверная дата: ничего не загружается
    response = admin_client.post(url, {"file": _file(bulk_import.COACH_HEADER_FULL, [
        ["Новый", "Иван", "", "", "", "вчера"]])}, follow=True)
    assert not Coach.objects.filter(last_name="Новый").exists() and "дата рождения" in response.content.decode()
