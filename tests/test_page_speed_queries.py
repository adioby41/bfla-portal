"""Медленные страницы проверки бота (10.12.2026): реестр спортсменов и вкладка «Результаты».
Число запросов не должно расти с числом видов и участников, а быстрая проверка скрытых карточек совпадает с точной."""

from datetime import date
from decimal import Decimal as D

from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from apps.athletes.models import Athlete, PersonalBest, ProtocolResult
from apps.athletes.services.visibility import has_results_q, hidden_qs, public_q
from apps.competitions.models import Discipline
from apps.protocols.models import HeatEntry
from tests.test_athlete_visibility import mk
from tests.test_start_lists import comp  # noqa: F401


def test_public_q_matches_has_results_q(db):
    mk("Пустая")
    mk("Изwa", wa_url="https://worldathletics.org/athletes/x-1")
    done, pb = mk("Срезультатом"), mk("Слр")
    lj = Discipline.objects.get(code="long-jump")
    ProtocolResult.objects.create(athlete=done, discipline=lj, result="4.10", value="4.10", date=date(2026, 5, 1),
                                  competition="Первенство")
    PersonalBest.objects.create(athlete=pb, discipline=lj, result="4.20", value="4.20", date=date(2026, 5, 1))
    exact = set(Athlete.objects.filter(has_results_q()).values_list("pk", flat=True))
    assert set(Athlete.objects.filter(public_q()).values_list("pk", flat=True)) == exact
    assert set(hidden_qs().values_list("pk", flat=True)) == set(Athlete.objects.values_list("pk", flat=True)) - exact
    assert "Пустая" in set(hidden_qs().values_list("last_name", flat=True))


def test_results_tab_queries_do_not_grow_with_events(admin_client, client, comp):
    admin_client.post(reverse("protocols:build", args=[comp.pk]))
    items = list(HeatEntry.objects.filter(heat__event__competition=comp))
    assert len(items) > 10
    for n, item in enumerate(items):
        item.result_value = D("10.00") + n
        item.result = f"{item.result_value:.2f}"
        item.save()
    comp.events.update(results_official_at=timezone.now())
    with CaptureQueriesContext(connection) as q:
        page = client.get(reverse("competitions:detail", args=[comp.pk]) + "?tab=results")
    assert page.status_code == 200
    # было по 6 запросов на вид и по 2 на каждую строку командного зачёта (около тысячи на Чемпионате)
    assert len(q.captured_queries) < 40, len(q.captured_queries)


def test_results_tab_with_start_lists_no_query_per_row(admin_client, client, comp):
    """14.12.2026: под результатами вида стартовый список; принадлежность и подпись забега не ходят в базу на строку."""
    admin_client.post(reverse("protocols:build", args=[comp.pk]))
    items = list(HeatEntry.objects.filter(heat__event__competition=comp))
    for n, item in enumerate(items):
        item.result_value = D("10.00") + n
        item.result = f"{item.result_value:.2f}"
        item.save()
    comp.events.update(results_official_at=timezone.now())
    comp.start_published_at = timezone.now()
    comp.save(update_fields=["start_published_at"])
    with CaptureQueriesContext(connection) as q:
        page = client.get(reverse("competitions:detail", args=[comp.pk]) + "?tab=results")
    assert page.status_code == 200
    assert "Стартовый список" in page.content.decode()
    assert len(q.captured_queries) < 30, len(q.captured_queries)   # было 54: по запросу области на каждую строку


def test_warm_results_tabs_puts_fresh_html_in_cache(comp, settings):
    from django.core.cache import cache

    from apps.competitions import views as cv

    settings.CACHES = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}}
    cache.clear()
    comp.published = True
    comp.start_date = timezone.localdate()
    comp.save(update_fields=["published", "start_date"])
    assert cv.warm_results_tabs() >= 1
    assert cache.get(f"results-tab:{comp.pk}:last") is not None
