"""Приём заявки с ошибками, доработка после дедлайна, удаление сформированного круга, равенство на q, тестовые данные."""

from datetime import timedelta
from decimal import Decimal as D

from django.core.management import call_command
from django.urls import reverse
from django.utils import timezone

from apps.entries.models import Entry, EntryRow
from apps.protocols.models import HeatEntry
from apps.protocols.services import advance
from tests.test_entries_flow import setup  # noqa: F401
from tests.test_rep_resubmit import _submit
from tests.test_start_lists import comp  # noqa: F401


def test_secretary_cannot_accept_entry_with_errors_or_draft(client, admin_client, setup):
    entry = _submit(client, setup, setup["athletes"][:1])
    EntryRow.objects.filter(entry=entry).update(seed_result="")          # ошибка: нет заявочного
    admin_client.post(reverse("entries:organizer_entry", args=[entry.pk]), {"status": "accepted"})
    entry.refresh_from_db()
    assert entry.status == Entry.Status.SUBMITTED
    Entry.objects.filter(pk=entry.pk).update(status=Entry.Status.WITHDRAWN)
    admin_client.post(reverse("entries:organizer_entry", args=[entry.pk]), {"status": "rejected"})
    entry.refresh_from_db()
    assert entry.status == Entry.Status.WITHDRAWN


def test_returned_entry_can_be_fixed_after_deadline(client, admin_client, setup):
    entry = _submit(client, setup, setup["athletes"][:1])
    admin_client.post(reverse("entries:organizer_entry", args=[entry.pk]), {"status": "returned", "comment": "Поправьте"})
    comp = setup["comp"]
    comp.entries_deadline = timezone.now() - timedelta(hours=1)
    comp.save()
    row = entry.rows.get()
    client.post(reverse("entries:update_row", args=[entry.pk, row.pk]), {"seed_result": "7.40"})
    row.refresh_from_db()
    assert row.seed_result == "7.40"
    client.post(reverse("entries:confirm", args=[entry.pk]), {"agree": "1"})
    entry.refresh_from_db()
    assert entry.status == Entry.Status.SUBMITTED


def test_q_tie_on_last_place_takes_both():
    rows = [{"heat": 1, "place": 1, "value": D("6.70"), "status": ""},
            {"heat": 1, "place": 2, "value": D("6.80"), "status": ""},
            {"heat": 2, "place": 2, "value": D("6.80"), "status": ""},
            {"heat": 2, "place": 3, "value": D("6.90"), "status": ""}]
    assert len(advance.take_with_ties(sorted(rows, key=lambda r: r["value"]), 2)) == 3
    assert len(advance.pick_qualifiers(rows, 1, 1, True)) == 3


def test_drop_last_round_without_results(admin_client, comp):
    admin_client.post(reverse("protocols:build", args=[comp.pk]))
    event = comp.events.get(discipline__code="run-60")
    admin_client.post(reverse("protocols:toggle_rounds", args=[event.pk]))
    admin_client.post(reverse("protocols:set_advance", args=[event.pk]), {"mode": "final", "final-place": 2, "final-time": 2})
    items = list(HeatEntry.objects.filter(heat__event=event))
    admin_client.post(reverse("protocols:results", args=[event.pk]),
                      {f"time-{i.pk}": f"7.{10 + n:02d}" for n, i in enumerate(items)})
    admin_client.post(reverse("protocols:confirm", args=[event.pk]))
    assert advance.later_rounds(event)
    page = admin_client.post(reverse("protocols:results", args=[event.pk]), {f"time-{items[0].pk}": "6.50"},
                             follow=True).content.decode()
    assert "уже сформирован следующий" in page
    admin_client.post(reverse("protocols:drop_round", args=[event.pk]))
    event.refresh_from_db()
    assert not advance.later_rounds(event) and event.results_official_at is None


def test_seed_chrb_entries_have_no_blocking_errors(db):
    from apps.entries.services import checks

    call_command("seed_chrb_2026")
    for entry in Entry.objects.all():
        assert not checks.has_errors(checks.entry_issues(entry)), entry.organization.name
