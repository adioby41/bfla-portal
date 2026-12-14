"""Правки Димы 11.12.2026: ветер при заступе, попытки в рамке, «в/к» и пустые высоты в техническом протоколе,
заявка на рекорд на 2 листа."""

from io import BytesIO
from types import SimpleNamespace

from django.urls import reverse
from pypdf import PdfReader

from apps.protocols.models import HeatEntry
from apps.protocols.services import result_doc as rd
from tests.test_start_lists import comp  # noqa: F401


def _text(response) -> str:
    return "".join(p.extract_text() for p in PdfReader(BytesIO(response.content)).pages)


def test_foul_keeps_wind():
    item = SimpleNamespace(attempts=[{"m": "X", "w": "-0.6"}, {"m": "6.68", "w": "+1.1"}], result="6.68")
    cells = rd.attempt_cells(item, 3)
    assert cells[0] == {"m": "X", "w": "-0.6", "cls": "att x"}
    assert cells[1]["cls"] == "att best"


def test_box_attempts_marks_first_and_last():
    t = rd.Table([rd.Col("М", 8)], rows=[{"cells": [rd._cell(1, "pl"), rd._cell("6.10", "att"), rd._cell("X", "att x"),
                                                     rd._cell("6.20", "att best"), rd._cell(912, "r")]}])
    rd.box_attempts(t)
    cls = [c["cls"] for c in t.rows[0]["cells"]]
    assert t.boxed and cls[0] == "pl" and cls[4] == "r"
    assert "a1" in cls[1] and "aN" in cls[3] and all("bx" in c for c in cls[1:4])
    empty = rd.Table([rd.Col("М", 8)], rows=[{"cells": [rd._cell(1, "pl")]}])
    rd.box_attempts(empty)
    assert not empty.boxed


def test_tech_protocol_marks_out_of_competition(admin_client, comp):
    admin_client.post(reverse("protocols:build", args=[comp.pk]))
    lj = comp.events.get(discipline__code="long-jump")
    he = HeatEntry.objects.filter(heat__event=lj).order_by("position").first()
    row = he.entry_row
    row.participation, row.region_part, row.region2_part = "vk", "", ""
    row.save(update_fields=["participation", "region_part", "region2_part"])
    from apps.protocols import views

    b = views._event_block(lj)
    views._tech_sections(b)
    marked = [i for s in b["tech"] for i in s["items"] if i.tech_vk]
    assert [i.pk for i in marked] == [he.pk] and "в/к" in str(marked[0].tech_name)
    assert any(s["has_vk"] for s in b["tech"])
    text = _text(admin_client.get(reverse("protocols:event_tech_pdf", args=[lj.pk])))
    assert "вне конкурса" in text


def test_tech_high_jump_blank_heights_are_white():
    from django.template.loader import get_template

    src = get_template("protocols/tech_pdf.html").template.source
    assert 'class="hh{% if not h %} hb{% endif %}"' in src and "table.tg th.hb { background: #fff;" in src
    assert ".sect { break-inside: avoid; }" in src          # забег не рвётся по листам


def test_record_blank_fits_two_pages(admin_client, comp):
    admin_client.post(reverse("protocols:build", args=[comp.pk]))
    blank = admin_client.get(reverse("protocols:judge_forms_pdf", args=[comp.pk]), {"kind": "record"})
    assert len(PdfReader(BytesIO(blank.content)).pages) == 2
