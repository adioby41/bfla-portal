"""Техпротокол и бланки судей: готовые PDF на диске по хешу HTML, заготовка в фоне, удаление через неделю после старта."""

from datetime import date, timedelta

from django.core.files.storage import default_storage
from django.urls import reverse
from django.utils import timezone

from apps.protocols.models import Heat
from apps.protocols.services import pdf_store
from tests.test_start_lists import comp  # noqa: F401

import pytest


@pytest.fixture
def renders(monkeypatch):
    calls = []

    def fake(template, context, base_url=None):
        from io import BytesIO

        from pypdf import PdfWriter

        calls.append(template)
        writer = PdfWriter()
        writer.add_blank_page(100, 100 + len(calls))
        out = BytesIO()
        writer.write(out)
        return out.getvalue()

    monkeypatch.setattr("apps.protocols.views.render_pdf", fake)
    return calls


def _files(comp):
    try:
        return default_storage.listdir(f"{pdf_store.ROOT}/{comp.pk}")[1]
    except FileNotFoundError:
        return []


def test_tech_protocol_parts_from_disk_only_changed_event_rendered(db, admin_client, comp, renders):
    admin_client.post(reverse("protocols:build", args=[comp.pk]))
    url = reverse("protocols:competition_tech_pdf", args=[comp.pk])
    assert admin_client.get(url).status_code == 200
    first = len(renders)
    assert first > 1 and len(_files(comp)) == first + 1                # части и склейка
    admin_client.get(url)
    assert len(renders) == first                                       # второй раз ничего не собирается
    run = comp.events.get(discipline__code="run-60")
    heat = Heat.objects.filter(event=run).first()
    a, b = list(heat.entries.order_by("position"))[:2]
    a.position, b.position = b.position, a.position
    a.save()
    b.save()
    admin_client.get(url)
    assert 1 <= len(renders) - first < first                           # только изменившийся вид


def test_judge_forms_from_disk_time_of_issue_does_not_matter(db, admin_client, comp, renders, monkeypatch):
    admin_client.post(reverse("protocols:build", args=[comp.pk]))
    url = reverse("protocols:judge_forms_pdf", args=[comp.pk])
    first = admin_client.get(url).content
    assert first.startswith(b"%PDF")
    later = timezone.now() + timedelta(minutes=7)
    monkeypatch.setattr(timezone, "now", lambda: later)
    assert admin_client.get(url).content == first and len(renders) == 1


def test_warm_builds_ahead_and_purge_after_a_week(db, admin_client, comp, renders, monkeypatch):
    admin_client.post(reverse("protocols:build", args=[comp.pk]))
    note = pdf_store.warm(today=comp.start_date - timedelta(days=3))
    assert "готово документов" in note and _files(comp)
    n = len(renders)
    admin_client.get(reverse("protocols:competition_tech_pdf", args=[comp.pk]))
    admin_client.get(reverse("protocols:judge_forms_pdf", args=[comp.pk]))
    assert len(renders) == n                                           # организатор получает готовое
    monkeypatch.setattr(timezone, "localdate", lambda: comp.start_date + timedelta(days=8))
    assert pdf_store.purge() > 0 and _files(comp) == []
    admin_client.get(reverse("protocols:competition_tech_pdf", args=[comp.pk]))
    assert len(renders) > n and _files(comp) == []                     # после недели — по запросу, без файлов
