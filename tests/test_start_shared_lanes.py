"""600 м в манеже: по два человека на дорожке. Порядок внутри дорожки всегда один и тот же, иначе сверка
свежести PDF «видит» новый состав, и стартовый зря собирается заново на каждом втором открытии (24.12.2026)."""

from django.urls import reverse

from apps.competitions.models import CompetitionEvent
from apps.protocols.models import Heat, HeatEntry
from apps.protocols.services import published
from tests.test_start_lists import comp  # noqa: F401


def _shared_lanes(comp):
    run = comp.events.get(discipline__code="run-60")
    for heat in run.heats.all():
        for n, item in enumerate(heat.entries.order_by("position", "pk")):
            HeatEntry.objects.filter(pk=item.pk).update(position=n // 2 + 1)
    return run


def _hash(run):
    event = (CompetitionEvent.objects.select_related("competition", "discipline", "age_group")
             .prefetch_related("heats__entries__entry_row").get(pk=run.pk))
    return published.start_hash(event)


def test_start_hash_does_not_depend_on_row_order_in_database(admin_client, comp):
    admin_client.post(reverse("protocols:build", args=[comp.pk]))
    run = _shared_lanes(comp)
    before = _hash(run)
    # правка строки (бригада отметила явку) переносит её в конец таблицы PostgreSQL
    first = Heat.objects.filter(event=run).first().entries.order_by("position", "pk").first()
    HeatEntry.objects.filter(pk=first.pk).update(position=first.position)
    assert _hash(run) == before
    comp.refresh_from_db()
    comp.start_published_at = comp.entries_deadline
    batch = {e.pk: published.start_hash(e) for e in published.start_events(comp)}   # так сверяет планировщик
    assert batch[run.pk] == before

