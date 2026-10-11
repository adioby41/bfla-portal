"""Call room: время вызова считается от начала вида и показывается на странице мероприятия."""

from datetime import datetime, timedelta

from django.urls import reverse
from django.utils import timezone

from apps.competitions.services import callroom
from tests.test_start_lists import comp  # noqa: F401


def test_callroom_times_and_info_tab(db, client, comp):
    start = timezone.make_aware(datetime(2026, 5, 29, 12, 0))
    run = comp.events.get(discipline__code="run-60")
    jump = comp.events.get(discipline__code="long-jump")
    run.start_at = start
    run.save()
    jump.start_at = start
    jump.save()
    comp.published = True
    comp.save()
    assert callroom.call_time(comp, run)[1] == start - timedelta(minutes=comp.callroom_track_min)
    assert callroom.call_time(comp, jump)[1] == start - timedelta(minutes=comp.callroom_field_min)
    page = client.get(reverse("competitions:detail", args=[comp.pk])).content.decode()
    assert "Call room" in page and "11:00" in page and "11:20" in page           # техника 60 мин, бег 40 мин
