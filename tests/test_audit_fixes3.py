"""Сохранение ввода результатов не затирает чужие правки и тысячные из Lynx."""

from decimal import Decimal as D

from django.urls import reverse

from apps.protocols.models import HeatEntry
from apps.protocols.services import results_apply
from tests.test_start_lists import comp  # noqa: F401


def _run60(admin_client, comp):
    admin_client.post(reverse("protocols:build", args=[comp.pk]))
    event = comp.events.get(discipline__code="run-60")
    return event, list(HeatEntry.objects.filter(heat__event=event).order_by("heat__number", "position"))


def test_save_touches_only_posted_entries(admin_client, comp):
    event, items = _run60(admin_client, comp)
    a, b = items[:2]
    url = reverse("protocols:results", args=[event.pk])
    admin_client.post(url, {f"time-{a.pk}": "6.90"})
    admin_client.post(url, {f"time-{b.pk}": "7.00"})          # в форме только вторая запись
    a.refresh_from_db()
    assert a.result == "6.90"


def test_stale_page_does_not_overwrite_newer_result(admin_client, comp):
    event, items = _run60(admin_client, comp)
    a = items[0]
    url = reverse("protocols:results", args=[event.pk])
    stale = results_apply.fingerprint(a)                       # страница открыта до прихода результата
    admin_client.post(url, {f"time-{a.pk}": "6.90"})          # результат пришёл (Lynx или вторая вкладка)
    page = admin_client.post(url, {f"time-{a.pk}": "", f"seen-{a.pk}": stale}, follow=True).content.decode()
    a.refresh_from_db()
    assert a.result == "6.90" and "Не перезаписаны" in page
    fresh = results_apply.fingerprint(a)
    admin_client.post(url, {f"time-{a.pk}": "6.95", f"seen-{a.pk}": fresh})
    a.refresh_from_db()
    assert a.result == "6.95"


def test_resave_keeps_thousandths(admin_client, comp):
    event, items = _run60(admin_client, comp)
    a = items[0]
    url = reverse("protocols:results", args=[event.pk])
    admin_client.post(url, {f"time-{a.pk}": "6.912"})
    a.refresh_from_db()
    assert a.result == "6.92" and a.result_value == D("6.912")
    admin_client.post(url, {f"time-{a.pk}": "6.92"})           # форма показывает округлённое, пересохранили без правки
    a.refresh_from_db()
    assert a.result_value == D("6.912")
