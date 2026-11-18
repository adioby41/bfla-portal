"""Рекорды РБ: разбор видов, загрузка, рекорд по возрасту вида, рекорд в протоколах, страница рекордов."""

import json
from datetime import date
from pathlib import Path

from django.urls import reverse

from apps.athletes.models import NationalRecord
from apps.athletes.services import records
from apps.competitions.models import AgeGroup, CompetitionEvent, Discipline
from tests.test_start_lists import comp  # noqa: F401

DATA = Path(__file__).resolve().parent.parent / "docs" / "sources" / "records_bfla.json"


def test_parse_discipline_names():
    assert records.parse_discipline("100м") == ("run-100", "", False)
    assert records.parse_discipline("200м (ш/т)") == ("run-200-sh", "", True)
    assert records.parse_discipline("110м с барьерами (0.99)") == ("hurdles-110", "0.99", False)
    assert records.parse_discipline("3000м с препятствиями")[0] == "steeple-3000"
    assert records.parse_discipline("спортивная ходьба 20км")[0] == "walk-20km"
    assert records.parse_discipline("спортивная ходьба 5000м (ш/т)")[0] == "walk-5000-sh"
    assert records.parse_discipline("толкание ядра (5кг)") == ("shot-put", "5кг", False)
    assert records.parse_discipline("прыжок в высоту")[0] == "high-jump"
    assert records.parse_discipline("10-борье (0.99, 6кг, 1.75кг)")[0] == "combined-10"
    assert records.parse_discipline("7-борье (ш/т)")[0] == "combined-7-sh"
    assert records.parse_discipline("эстафета 4х400м (ш/т)", "M")[0] == "relay-4x400-sh"
    assert records.parse_discipline("эстафета 4х400м", "X")[0] == "relay-mixed-4x400"
    assert records.parse_discipline("1 миля")[0] is None and records.parse_discipline("марафон (42.195км)")[0] is None


def test_import_real_file_and_record_for_event_by_age(db, comp):
    rows = json.loads(DATA.read_text(encoding="utf-8"))
    created, updated, unmatched = records.import_records(rows)
    assert created + updated == len(rows) and created > 300          # одинаковые названия на сайте схлопываются
    assert records.import_records(rows)[0] == 0                       # повторная загрузка не плодит записи
    adult = NationalRecord.objects.get(category="RB", sex="M", source_name="100м")
    assert (adult.result, adult.discipline.code, adult.value) == ("10.27", "run-100", adult.value)
    assert adult.date == date(1994, 5, 28) and "Корнелюк" in adult.athletes

    sen = comp.age_groups.get(category="SEN")
    u18 = AgeGroup.objects.create(competition=comp, category="U18", birth_year_from=2010, birth_year_to=2011)
    u16 = AgeGroup.objects.create(competition=comp, category="U16", birth_year_from=2012, birth_year_to=2013)
    d100 = Discipline.objects.get(code="run-100")
    ev_sen = CompetitionEvent.objects.create(competition=comp, discipline=d100, age_group=sen, sex="M")
    ev_u18 = CompetitionEvent.objects.create(competition=comp, discipline=d100, age_group=u18, sex="M")
    ev_u16 = CompetitionEvent.objects.create(competition=comp, discipline=d100, age_group=u16, sex="M")
    assert records.record_text(records.record_for_event(ev_sen)).startswith("10.27 Корнелюк")
    young = records.record_for_event(ev_u18)
    assert young.category == "U18" and young.result == "10.75"          # по возрасту, а не взрослый
    assert records.record_for_event(ev_u16) == young                     # у U16 своего списка нет: рекорд U18


def test_record_in_protocols_and_public_page(admin_client, client, comp):
    rows = json.loads(DATA.read_text(encoding="utf-8"))
    records.import_records(rows)
    admin_client.post(reverse("protocols:build", args=[comp.pk]))
    lj = comp.events.get(discipline__code="long-jump")
    for name in ("protocols:event_pdf", "protocols:event_results_pdf", "protocols:event_tech_pdf"):
        response = admin_client.get(reverse(name, args=[lj.pk]))
        assert response.status_code == 200
        if response["Content-Type"] != "application/pdf":
            page = response.content.decode()
            assert ("Рек. РБ:" in page or "Рекорд РБ" in page) and "Главацкий" in page   # прыжок в длину, мужчины, взрослые: 8.33
    # публичная страница рекордов
    page = client.get(reverse("athletes:records"), {"c": "RB", "s": "M"}).content.decode()
    assert "Рекорды Республики Беларусь" in page and "Корнелюк" in page
    assert "Корнелюк" not in client.get(reverse("athletes:records"), {"c": "U18", "s": "F"}).content.decode()
