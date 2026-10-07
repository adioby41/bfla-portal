"""Спортивные объекты: число дорожек стадиона, прямой и круга берётся из объекта соревнования."""

import random

from django.core.management import call_command
from django.urls import reverse

from apps.competitions.models import Competition, CompetitionEvent, Discipline, Venue
from apps.protocols.services import seeding, start_lists
from tests.test_start_lists import comp  # noqa: F401


def _event(comp, code, sex="M"):
    return CompetitionEvent.objects.get_or_create(
        competition=comp, discipline=Discipline.objects.get(code=code), age_group=comp.age_groups.get(), sex=sex)[0]


def test_default_lanes_without_venue_unchanged(comp):
    assert start_lists.default_lanes(_event(comp, "run-60")) == 8
    assert start_lists.default_lanes(_event(comp, "run-400-sh")) == 6


def test_indoor_venue_straight_and_oval_lanes(comp):
    comp.arena = Venue.objects.create(name="Манеж", kind="indoor", straight_lanes=6, oval_lanes=4)
    comp.save()
    assert start_lists.default_lanes(_event(comp, "run-60")) == 6
    assert start_lists.default_lanes(_event(comp, "hurdles-60", "F")) == 6
    assert start_lists.default_lanes(_event(comp, "run-200-sh")) == 4
    assert start_lists.default_lanes(_event(comp, "run-800-sh")) is None


def test_stadium_venue_lanes(comp):
    comp.arena = Venue.objects.create(name="Стадион", kind="stadium", lanes=6)
    comp.save()
    assert start_lists.default_lanes(_event(comp, "run-100")) == 6
    assert start_lists.default_lanes(_event(comp, "run-1500")) is None


def test_start_uses_venue_lanes_for_heats(comp):
    comp.arena = Venue.objects.create(name="Манеж", kind="indoor", straight_lanes=4, oval_lanes=4)
    comp.save()
    start_lists.build_start(comp, seed=1)
    run60 = comp.events.get(discipline__code="run-60")
    sizes = sorted(h.entries.count() for h in run60.heats.all())
    assert max(sizes) <= 4 and len(sizes) == 3 and sum(sizes) == 11     # 11 человек по 4 дорожкам: три забега


def test_draw_for_four_lanes_gives_unique_lanes():
    starters = [seeding.Starter(key=i, seed=None) for i in range(4)]
    lanes = seeding.draw_lanes(starters, 4, random.Random(1))
    assert sorted(lanes.values()) == [1, 2, 3, 4]


def test_venues_page_create_and_edit(admin_client, db):
    url = reverse("competitions:manage_venues")
    assert admin_client.get(url).status_code == 200
    admin_client.post(url, {"name": "Манеж Тест", "city": "Минск", "kind": "indoor", "lanes": 8, "straight_lanes": 6,
                            "oval_lanes": 4})
    v = Venue.objects.get(name="Манеж Тест")
    assert (v.straight_lanes, v.oval_lanes) == (6, 4)
    admin_client.post(reverse("competitions:manage_venue", args=[v.pk]),
                      {"name": "Манеж Тест", "city": "Минск", "kind": "indoor", "lanes": 8, "straight_lanes": 8, "oval_lanes": 5})
    v.refresh_from_db()
    assert (v.straight_lanes, v.oval_lanes) == (8, 5)
    bad = admin_client.post(url, {"name": "Х", "kind": "stadium", "lanes": 20, "straight_lanes": 8, "oval_lanes": 6})
    assert "От 1 до 12" in bad.content.decode() and not Venue.objects.filter(name="Х").exists()


def test_seeded_test_competitions_use_olimpiec_with_four_lane_oval(db):
    call_command("seed_chrb_2026")
    comp = Competition.objects.get(name__startswith="ТЕСТ. Открытый чемпионат")
    assert comp.arena.straight_lanes == 8 and comp.arena.oval_lanes == 4
    event = comp.events.get(discipline__code="run-400-sh", sex="M")
    assert start_lists.default_lanes(event) == 4
