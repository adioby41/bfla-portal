"""Защита результатов от пересборки старта, общие места в финале по времени, граница заявочного 800 м."""

from django.urls import reverse

from apps.competitions.services.results import result_spec
from apps.entries.services import validation as v
from apps.protocols.models import HeatEntry
from tests.test_start_lists import comp  # noqa: F401


def _entries(event):
    return list(HeatEntry.objects.filter(heat__event=event).order_by("heat__number", "position"))


def test_rebuild_start_keeps_events_with_results(admin_client, comp):
    admin_client.post(reverse("protocols:build", args=[comp.pk]))
    run60 = comp.events.get(discipline__code="run-60")
    first = _entries(run60)[0]
    admin_client.post(reverse("protocols:results", args=[run60.pk]), {f"time-{first.pk}": "6.90"})
    admin_client.post(reverse("protocols:build", args=[comp.pk]))
    first.refresh_from_db()
    assert first.result == "6.90"


def test_redraw_refuses_event_with_results(admin_client, comp):
    admin_client.post(reverse("protocols:build", args=[comp.pk]))
    run60 = comp.events.get(discipline__code="run-60")
    first = _entries(run60)[0]
    admin_client.post(reverse("protocols:results", args=[run60.pk]), {f"time-{first.pk}": "6.90"})
    admin_client.post(reverse("protocols:redraw", args=[run60.pk]))
    assert HeatEntry.objects.filter(pk=first.pk, result="6.90").exists()


def test_timed_final_places_are_overall_across_heats(admin_client, comp):
    admin_client.post(reverse("protocols:build", args=[comp.pk]))
    run60 = comp.events.get(discipline__code="run-60")
    items = _entries(run60)
    heats = sorted({i.heat.number for i in items})
    assert len(heats) > 1 and not run60.multi_round
    slow = [i for i in items if i.heat.number == heats[0]][0]
    fast = [i for i in items if i.heat.number == heats[1]][0]
    admin_client.post(reverse("protocols:results", args=[run60.pk]),
                      {f"time-{slow.pk}": "7.10", f"time-{fast.pk}": "6.80"})
    slow.refresh_from_db()
    fast.refresh_from_db()
    assert (fast.place, slow.place) == (1, 2)


def test_800m_seed_of_elite_runner_is_valid():
    spec = result_spec("run", "run-800", 800, "time")
    assert spec.min_value < v.parse_result("1:47.86", "time")
    assert spec.min_value > v.parse_result("1:30.00", "time")
    spec1500 = result_spec("run", "run-1500", 1500, "time")
    assert spec1500.min_value < v.parse_result("3:26.00", "time")
