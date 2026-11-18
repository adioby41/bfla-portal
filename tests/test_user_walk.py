"""Пользовательский smoke-прогон: гость по публичным страницам, аноним на закрытые — редирект на вход,
представитель не лезет в чужое, секретарь доводит вид до официального результата."""

import pytest
from django.contrib.auth import get_user_model
from django.urls import reverse

from apps.accounts.models import Organization, Profile
from apps.protocols.models import HeatEntry
from tests.test_start_lists import comp  # noqa: F401

PUBLIC = ["competitions:home", "athletes:registry", "athletes:coaches", "athletes:records"]
GUARDED = ["entries:my", "athletes:my", "competitions:manage", "protocols:start"]


def test_guest_public_pages(client, comp):
    comp.published = True
    comp.save()
    for name in PUBLIC:
        assert client.get(reverse(name)).status_code == 200, name
    page = client.get(reverse("competitions:detail", args=[comp.pk])).status_code
    assert page == 200


def test_anonymous_redirected_to_login(client, comp):
    for name, args in [("entries:my", None), ("athletes:my", None),
                       ("competitions:manage", None), ("protocols:start", [comp.pk])]:
        response = client.get(reverse(name, args=args) if args else reverse(name))
        assert response.status_code == 302 and "/login" in response.url, (name, response.status_code)


def test_representative_cannot_touch_foreign_protocols(client, admin_client, comp):
    """Представитель не открывает кабинет организатора, чужие итоговые PDF и ввод результатов."""
    admin_client.post(reverse("protocols:build", args=[comp.pk]))
    rep = get_user_model().objects.create_user("walk-rep", password="x-test-123")
    Profile.objects.create(user=rep, organization=Organization.objects.get(name="Брестская область"))
    client.force_login(rep)
    assert client.get(reverse("competitions:manage")).status_code == 403
    event = comp.events.first()
    assert client.get(reverse("protocols:results", args=[event.pk])).status_code == 403
    assert client.get(reverse("protocols:event_results_pdf", args=[event.pk])).status_code == 403
    assert client.get(reverse("entries:organizer", args=[comp.pk])).status_code == 403
    assert client.get(reverse("entries:builder", args=[999999])).status_code == 404


def test_secretary_flow_build_results_confirm(admin_client, comp):
    """Секретарь: старт, ввод результата, утверждение — публичная страница это показывает."""
    from django.utils import timezone

    comp.published = True
    comp.save()
    admin_client.post(reverse("protocols:build", args=[comp.pk]))
    run60 = comp.events.get(discipline__code="run-60")
    heat = run60.heats.order_by("number").first()
    item = HeatEntry.objects.filter(heat=heat).select_related("entry_row").first()
    admin_client.post(reverse("protocols:results", args=[run60.pk]), {f"time-{item.pk}": "7.01"})
    admin_client.post(reverse("protocols:confirm", args=[run60.pk]))
    run60.refresh_from_db()
    assert run60.results_official_at is not None
    detail = reverse("competitions:detail", args=[comp.pk]) + "?tab=results"
    assert "7.01" in client_page(admin_client, detail)


def client_page(client, url):
    return client.get(url).content.decode()
