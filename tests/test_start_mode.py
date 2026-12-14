"""Старт 500–800 м по дорожкам или общий (Дима, 11.12.2026): от настройки «Дор» или «Пор»."""

from django.urls import reverse

from apps.competitions.models import CompetitionEvent, Discipline
from apps.protocols.models import Heat, HeatEntry
from apps.protocols.services import start_lists
from tests.test_rounds import html_protocols  # noqa: F401
from tests.test_start_lists import comp  # noqa: F401


def test_start_mode_lanes_or_common(db, admin_client, comp):
    admin_client.post(reverse("protocols:build", args=[comp.pk]))
    run = comp.events.get(discipline__code="run-60")
    disc = Discipline.objects.filter(group="run", distance_m=800, short_track=False).first() or \
        Discipline.objects.filter(group="run", distance_m=800).first()
    ev = CompetitionEvent.objects.create(competition=comp, discipline=disc, age_group=run.age_group, sex=run.sex,
                                         start_at=run.start_at)
    donor = HeatEntry.objects.filter(heat__event=run).first()
    heat = Heat.objects.create(event=ev, round=Heat.Round.FINAL, number=1)
    HeatEntry.objects.create(heat=heat, entry_row=donor.entry_row, athlete=donor.athlete, position=1)

    ev.lanes = 0
    ev.save()
    assert start_lists.event_lanes(ev) is None
    page = admin_client.get(reverse("protocols:event", args=[ev.pk])).content.decode()
    assert "set_start_mode" not in page and "start-mode" in page and "общий старт" in page
    assert ">Пор<" in admin_client.get(reverse("protocols:event_pdf", args=[ev.pk])).content.decode()

    admin_client.post(reverse("protocols:set_start_mode", args=[ev.pk]), {"mode": "lanes"})
    ev.refresh_from_db()
    assert ev.lanes and start_lists.event_lanes(ev) == ev.lanes
    assert ev.heats.exists()                                                # без строк заявки забеги не стираются
    assert ">Дор<" in admin_client.get(reverse("protocols:event_pdf", args=[ev.pk])).content.decode()

    admin_client.post(reverse("protocols:set_start_mode", args=[ev.pk]), {"mode": ""})
    ev.refresh_from_db()
    assert ev.lanes is None and start_lists.event_lanes(ev) == start_lists.default_lanes(ev)
    # 60 м: настройки нет
    assert "start-mode" not in admin_client.get(reverse("protocols:event", args=[run.pk])).content.decode()
