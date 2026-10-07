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


def test_competition_form_creates_new_venue_inline(admin_client, comp):
    """Объекта нет в базе: название и число дорожек пишутся прямо в настройках соревнования."""
    data = {"name": comp.name, "level": "cup", "season": "indoor", "city": "Бобруйск", "start_date": "2027-01-14",
            "end_date": "2027-01-16", "entries_deadline": "2027-01-12T18:00", "published": "on", "team_limit": 3,
            "max_team_disciplines": 2, "max_team_relays": 1, "affiliation_mode": "region",
            "new_arena_name": "Манеж Бобруйск", "new_arena_kind": "indoor", "new_arena_straight": 6,
            "new_arena_oval": 4}
    admin_client.post(reverse("competitions:manage_edit", args=[comp.pk]), data)
    comp.refresh_from_db()
    assert comp.arena.name == "Манеж Бобруйск" and (comp.arena.straight_lanes, comp.arena.oval_lanes) == (6, 4)
    assert comp.venue == "Манеж Бобруйск" and Venue.objects.filter(name="Манеж Бобруйск").count() == 1
    assert start_lists.default_lanes(_event(comp, "run-60")) == 6


def test_admin_uses_portal_style_with_logo(admin_client, db):
    page = admin_client.get("/admin/").content.decode()
    assert "admin-portal.css" in page and "logo-portal-bfla-white" in page and 'class="portal-brand"' in page
    assert "Данные портала" in page and "portal-brand-tag" in page and "Админка</span>" in page
