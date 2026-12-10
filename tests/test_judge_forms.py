"""Судейские бланки (Дима, 10.12.2026): форма соответствия электронных измерений на каждый вид метаний
и горизонтальных прыжков, лист проверки снарядов, чек-листы технического делегата и рефери."""

from io import BytesIO
from types import SimpleNamespace

from django.urls import reverse

from apps.protocols.services import judge_forms as jf
from tests.test_start_lists import comp  # noqa: F401


def _event(code):
    return SimpleNamespace(discipline=SimpleNamespace(code=code))


def test_which_events_get_forms():
    events = [_event(c) for c in ("run-100", "long-jump", "high-jump", "shot-put", "javelin", "combined-dec")]
    assert [e.discipline.code for e in jf.edm_events(events)] == ["long-jump", "shot-put", "javelin"]
    assert [e.discipline.code for e in jf.implement_events(events)] == ["shot-put", "javelin"]
    assert jf.implement_columns(_event("hammer")) == ["Масса, г", "Длина, мм", "Диаметр ядра, мм"]
    assert [p for _, p in jf.EDM_POINTS] == ["около 50%", "около 70%", "около 85%", "около 100%", "около 120%"]


def test_forms_pdf_has_headers_filled(admin_client, comp):
    from pypdf import PdfReader

    response = admin_client.get(reverse("protocols:judge_forms_pdf", args=[comp.pk]))
    assert response["Content-Disposition"].endswith(f"C{comp.pk}_AT-FORMS.pdf")
    import os
    if os.environ.get("FORMS_OUT"):
        open(os.environ["FORMS_OUT"], "wb").write(response.content)
    text = "".join(p.extract_text() for p in PdfReader(BytesIO(response.content)).pages)
    flat = text.replace(" ", "").lower()
    for part in ("формасоответствия", "прописнымибуквами", "измерениядоначалавида", "измеренияпослевида",
                 "техническийделегат", "рефери", comp.name.replace(" ", "").lower()):
        assert part in flat, part
    lj = comp.events.get(discipline__code="long-jump")
    one = admin_client.get(reverse("protocols:judge_forms_pdf", args=[comp.pk]), {"event": lj.pk})
    one_text = "".join(p.extract_text() for p in PdfReader(BytesIO(one.content)).pages).replace(" ", "").lower()
    assert "формасоответствия" in one_text and "техническийделегат" not in one_text
