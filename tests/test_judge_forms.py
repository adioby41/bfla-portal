"""Судейские бланки (Дима, 10.12.2026): форма соответствия электронных измерений на каждый вид метаний
и горизонтальных прыжков, лист проверки снарядов, чек-листы технического делегата и рефери."""

from io import BytesIO
from types import SimpleNamespace

from django.urls import reverse

from apps.protocols.services import judge_forms as jf
from tests.test_start_lists import comp  # noqa: F401


def _event(code, group="run"):
    return SimpleNamespace(discipline=SimpleNamespace(code=code, group=group, is_relay=group == "relay"))


def test_which_events_get_forms():
    events = [_event(c) for c in ("run-100", "long-jump", "high-jump", "shot-put", "javelin", "combined-dec")]
    assert [e.discipline.code for e in jf.edm_events(events)] == ["long-jump", "shot-put", "javelin"]
    assert [e.discipline.code for e in jf.implement_events(events)] == ["shot-put", "javelin"]
    assert jf.implement_columns(_event("hammer")) == ["Масса, г", "Длина, мм", "Диаметр ядра, мм"]
    assert [p for _, p in jf.EDM_POINTS] == ["около 50%", "около 70%", "около 85%", "около 100%", "около 120%"]
    # после вида — от лучшего результата (форма EA), подписи по WA CR28
    assert [p for _, p in jf.EDM_POINTS_AFTER] == ["около 50%", "около 65%", "около 80%", "около 90%", "около 100%"]
    assert jf.EDM_ROLES == ["Представитель службы измерений", "Судья по измерениям", "Старший судья", "Рефери"]
    events += [_event("pole-vault", "jump_v"), _event("relay-4x100", "relay")]
    assert [e.discipline.code for e in jf.personal_events(events)] == ["shot-put", "javelin", "pole-vault"]
    assert [e.discipline.code for e in jf.relay_events(events)] == ["relay-4x100"]


def test_dq_reasons_list():
    from apps.protocols.services import dq_reasons

    codes = dict(dq_reasons.choices())
    assert codes["TR16.8"] == "Фальстарт" and "TR24.7" in codes and "TR22.6.1" in codes
    assert all(c.startswith("TR") for c in codes)


def test_forms_pdf_has_headers_filled(admin_client, comp):
    from pypdf import PdfReader

    response = admin_client.get(reverse("protocols:judge_forms_pdf", args=[comp.pk]))
    assert response["Content-Disposition"].endswith(f"C{comp.pk}_AT-FORMS.pdf")
    import os
    if os.environ.get("FORMS_OUT"):
        open(os.environ["FORMS_OUT"], "wb").write(response.content)
    text = "".join(p.extract_text() for p in PdfReader(BytesIO(response.content)).pages)
    flat = text.replace(" ", "").lower()
    for part in ("формасоответствия", "прописнымибуквами", "контрольныеизмерениядоначалавида",
                 "контрольныеизмеренияпослевида", "представительслужбыизмерений", "личныеснаряды",
                 "протест/запрос", "апелляциявжюри", "снятие/заменаспортсмена", "изъятыепредметы",
                 "контрольобуви", "техническийделегат", "рефери", comp.name.replace(" ", "").lower()):
        assert part in flat, part
    lj = comp.events.get(discipline__code="long-jump")
    one = admin_client.get(reverse("protocols:judge_forms_pdf", args=[comp.pk]), {"event": lj.pk})
    one_text = "".join(p.extract_text() for p in PdfReader(BytesIO(one.content)).pages).replace(" ", "").lower()
    assert "формасоответствия" in one_text and "техническийделегат" not in one_text

    protest = admin_client.get(reverse("protocols:judge_forms_pdf", args=[comp.pk]), {"kind": "protest"})
    p_text = "".join(p.extract_text() for p in PdfReader(BytesIO(protest.content)).pages).replace(" ", "").lower()
    assert "протест/запрос" in p_text and "формасоответствия" not in p_text
