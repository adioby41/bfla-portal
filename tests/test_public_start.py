"""Публичные стартовые протоколы: вкладка «Старт» появляется после публикации секретарём."""

from django.urls import reverse

from apps.protocols.models import HeatEntry
from tests.test_start_lists import comp  # noqa: F401


def test_start_tab_is_public_only_after_publish(admin_client, client, comp):
    url = reverse("competitions:detail", args=[comp.pk])
    publish = reverse("protocols:publish_start", args=[comp.pk])
    admin_client.post(publish, {"action": "publish"})           # старта ещё нет
    comp.refresh_from_db()
    assert comp.start_published_at is None
    admin_client.post(reverse("protocols:build", args=[comp.pk]))
    name = HeatEntry.objects.filter(heat__event__competition=comp).first().athlete.full_name
    page = client.get(url + "?tab=start").content.decode()
    assert "?tab=start" not in page and name not in page
    admin_client.post(publish, {"action": "publish"})
    page = client.get(url + "?tab=start").content.decode()
    assert "?tab=start" in page and name in page and "Забег 1" in page
    admin_client.post(publish, {"action": "hide"})
    assert name not in client.get(url + "?tab=start").content.decode()


def test_only_secretary_publishes(client, comp):
    assert client.post(reverse("protocols:publish_start", args=[comp.pk]), {"action": "publish"}).status_code == 302
    comp.refresh_from_db()
    assert comp.start_published_at is None
