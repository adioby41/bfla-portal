"""Мелочи аудита: расписание в заявке, отзыв после окончательной, эстафетные команды в lynx.evt."""

from datetime import datetime, timedelta

from django.urls import reverse
from django.utils import timezone

from apps.entries.services import validation as v
from tests.test_entries_flow import setup  # noqa: F401
from tests.test_entry_validation import athlete, event, row, run
from tests.test_rep_resubmit import _submit


def test_close_starts_give_schedule_warning():
    start = datetime(2027, 1, 16, 14, 0)
    jump = dict(id=2, name="Длина", unit="distance")
    rows = [row(1, ev=1, part=v.L), row(2, ev=2, part=v.L, result="6.80")]
    events = [event(id=1, start=start), event(start=start + timedelta(minutes=10), **jump)]
    issues = run(rows, [athlete()], events)
    assert [(i.code, i.level) for i in issues] == [("schedule", "warning")] and "10 мин" in issues[0].message
    events[1] = event(start=start + timedelta(minutes=v.SCHEDULE_GAP_MIN), **jump)
    assert not run(rows, [athlete()], events)


def test_entry_in_final_forming_cannot_be_withdrawn(client, admin_client, setup):
    entry = _submit(client, setup, setup["athletes"][:1])
    entry.final_opened_at = timezone.now()
    entry.save()
    admin_client.post(reverse("entries:withdraw", args=[entry.pk]))
    entry.refresh_from_db()
    assert entry.status != entry.Status.WITHDRAWN
