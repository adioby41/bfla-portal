"""Техническое расписание: виды ложатся на график по секторам, видно, что идёт сейчас."""

from datetime import datetime, timedelta

from django.urls import reverse
from django.utils import timezone

from apps.competitions.services import timetable
from tests.test_start_lists import comp  # noqa: F401


def test_timetable_marks_now_next_and_stacks_overlaps(db, client, admin_client, comp):
    start = timezone.make_aware(datetime(2026, 5, 29, 12, 0))
    run = comp.events.get(discipline__code="run-60")
    jump = comp.events.get(discipline__code="long-jump")
    run.start_at, jump.start_at = start, start + timedelta(hours=3)
    run.save()
    jump.save()
    comp.published = True
    comp.save()
    table = timetable.build(comp, comp.events.select_related("discipline", "age_group").prefetch_related("heats__entries"),
                            now=start + timedelta(minutes=2))
    day = table[start.date()]
    names = [lane.name for lane in day["lanes"]]
    assert names[0] == "Беговая дорожка" and len(names) == 2
    assert day["lanes"][0].bars[0].state == "now" and day["lanes"][1].bars[0].state == "next"
    assert day["marker"] is not None and day["marker"] < day["width"]
    page = admin_client.get(reverse("competitions:timetable", args=[comp.pk])).content.decode()
    assert "Беговая дорожка" in page and "tt-bar" in page and "Скачать PDF" in page
    assert admin_client.get(reverse("competitions:timetable", args=[comp.pk]) + "?pdf=1").status_code == 200
    assert client.get(reverse("competitions:timetable", args=[comp.pk])).status_code in (302, 403)   # публике нельзя
    assert "Тех. расписание" not in client.get(reverse("competitions:detail", args=[comp.pk])).content.decode()
