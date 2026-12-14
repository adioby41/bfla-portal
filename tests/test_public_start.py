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


def test_tabs_follow_stages_per_event(admin_client, client, comp):
    """Вкладки по этапам (Дима 14.12.2026): «Участники» до стартовых, «Результаты» только при результатах,
    вид с результатами сразу уходит из стартовых (и из кнопки «Стартовые» в программе)."""
    from django.utils import timezone

    from apps.competitions.views import stage_tabs

    url = reverse("competitions:detail", args=[comp.pk])
    page = client.get(url).content.decode()
    assert "?tab=entered" in page and "?tab=start" not in page and "?tab=results" not in page

    admin_client.post(reverse("protocols:build", args=[comp.pk]))
    admin_client.post(reverse("protocols:publish_start", args=[comp.pk]), {"action": "publish"})
    comp.refresh_from_db()
    assert stage_tabs(comp) == {"entered": False, "start": True, "results": False}
    page = client.get(url).content.decode()
    assert "?tab=entered" not in page and "?tab=start" in page and "?tab=results" not in page

    events = list(comp.events.filter(heats__isnull=False).distinct())
    done = events[0]
    done.results_official_at = timezone.now()
    done.save(update_fields=["results_official_at"])
    names = set(HeatEntry.objects.filter(heat__event=done).values_list("athlete__last_name", flat=True))
    page = client.get(url + "?tab=start").content.decode()
    assert "?tab=results" in page
    others = set(HeatEntry.objects.filter(heat__event__in=events[1:]).values_list("athlete__last_name", flat=True))
    assert not any(n in page for n in names - others)
    program = client.get(url + "?tab=program").content.decode()
    page_url = reverse("competitions:event", args=[comp.pk, done.pk])
    assert f"{page_url}#result" in program and f"{page_url}#start" not in program

    for e in events[1:]:
        e.results_official_at = timezone.now()
        e.save(update_fields=["results_official_at"])
    page = client.get(url).content.decode()
    assert "?tab=start" not in page and "?tab=entered" not in page and "?tab=results" in page
