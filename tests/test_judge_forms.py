"""Судейские бланки (Дима, 10.12.2026): форма соответствия электронных измерений на каждый вид метаний
и горизонтальных прыжков, лист проверки снарядов, чек-листы технического делегата и рефери."""

from io import BytesIO

from pypdf import PdfReader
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
    assert response["Content-Disposition"].endswith(f"C{comp.pk}_AT-ALL.FORMS.pdf")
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
    assert protest["Content-Disposition"].endswith(f"C{comp.pk}_AT-ALL.PRT.pdf")
    # у каждого бланка своё имя, как у стартовых: вид, пол, круг, код бланка
    edm = admin_client.get(reverse("protocols:judge_forms_pdf", args=[comp.pk]), {"event": lj.pk, "kind": "edm"})
    assert edm["Content-Disposition"].endswith(f"C{comp.pk}_{jf.form_doc(lj, 'edm')}.pdf")
    assert jf.form_doc(lj, "edm").startswith("AT-LJ-") and jf.form_doc(lj, "edm").endswith(".EDM")
    assert one["Content-Disposition"].endswith(".FORMS.pdf") and "проверкасектора" in one_text
    sp = comp.events.filter(discipline__code="shot-put").first()
    if sp:
        many = admin_client.get(reverse("protocols:judge_forms_pdf", args=[comp.pk]), {"event": sp.pk})
        assert many["Content-Disposition"].endswith(".FORMS.pdf")
    assert [k for k, _ in jf.event_forms(lj)] == ["sector", "edm"]
    edm_text = "".join(p.extract_text() for p in PdfReader(BytesIO(edm.content)).pages)
    assert jf.form_doc(lj, "edm") in edm_text


def test_sector_readiness_checklist_summer_and_indoor(db):
    """Проверка сектора на готовность (Дима, 11.12.2026): длина летом — ветромер и флюгер, в манеже их нет."""
    from types import SimpleNamespace as NS

    from apps.protocols.services import judge_forms as jf

    def ev(code):
        return NS(discipline=NS(code=code))

    def text(code, indoor):
        return " ".join(t for _, items in jf.sector_checklist(ev(code), indoor) for t in items)

    summer, indoor = text("long-jump", False), text("long-jump", True)
    assert "Ветромер стоит в 20 м" in summer and "Флюгер" in summer
    assert "Ветромер стоит" not in indoor and "не нужны" in indoor
    assert "Флюгер" in text("high-jump", False) and "Флюгер" not in text("high-jump", True)
    assert "Ветромер стоит" not in text("high-jump", False)
    assert "Флюгер" in text("javelin", False) and "Флюгер" not in text("shot-put", False)
    assert "сеткой" in text("shot-put", True) and "створки" in text("hammer", False)
    assert "Бруски на заявленных" in text("triple-jump", False) and "Ящик для упора" in text("pole-vault", False)
    assert [e.discipline.code for e in jf.sector_events([ev("run-100"), ev("long-jump")])] == ["long-jump"]


def test_print_center_by_day_and_event(db, admin_client, comp):
    """Печать: одна кнопка на странице стартовых, за ней стартовые, технические и бланки на весь день и по видам."""
    from django.utils import timezone

    admin_client.post(reverse("protocols:build", args=[comp.pk]))
    start = admin_client.get(reverse("protocols:start", args=[comp.pk])).content.decode()
    assert reverse("protocols:print", args=[comp.pk]) in start and "Бланки судей" not in start
    page = admin_client.get(reverse("protocols:print", args=[comp.pk])).content.decode()
    assert "Стартовые за день" in page and "Технические за день" in page and "Бланки за день" in page
    assert "Проверка сектора" in page and "Call room: что нельзя брать (с картинками)" in page
    lj = comp.events.get(discipline__code="long-jump")
    day = timezone.localtime(lj.start_at).date().isoformat()
    r = admin_client.get(reverse("protocols:judge_forms_pdf", args=[comp.pk]), {"day": day})
    assert r.status_code == 200 and r["Content-Disposition"].endswith(f"AT-ALL.FORMS-{day}.pdf")
    text = "".join(p.extract_text() for p in PdfReader(BytesIO(r.content)).pages).replace(" ", "").lower()
    assert "проверкасектора" in text and "чек-лист" not in text


def test_national_record_application(db, admin_client, comp):
    """Заявка на рекорд РБ (Дима, 11.12.2026): пустой бланк и бланк вида с разделами по виду."""
    admin_client.post(reverse("protocols:build", args=[comp.pk]))
    blank = admin_client.get(reverse("protocols:judge_forms_pdf", args=[comp.pk]), {"kind": "record"})
    assert blank["Content-Disposition"].endswith("_AT-ALL.NR.pdf")
    text = "".join(p.extract_text() for p in PdfReader(BytesIO(blank.content)).pages).replace(" ", "").lower()
    assert "заявканарекорд" in text and "фотофиниш" in text and "судьяпоснарядам" in text
    lj = comp.events.get(discipline__code="long-jump")
    one = admin_client.get(reverse("protocols:judge_forms_pdf", args=[comp.pk]), {"event": lj.pk, "kind": "record"})
    assert one["Content-Disposition"].endswith(".NR.pdf")
    t = "".join(p.extract_text() for p in PdfReader(BytesIO(one.content)).pages).replace(" ", "").lower()
    assert "судьяпоизмерениям" in t and "фотофиниш" not in t and "судьяпоснарядам" not in t
