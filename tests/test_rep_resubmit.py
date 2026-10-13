"""Представитель: дозаявка после отправки и принятия, подача заново после отзыва."""

from django.urls import reverse

from apps.entries.models import Entry, EntryRow
from tests.test_entries_flow import setup  # noqa: F401


def _submit(client, setup, athletes):
    client.force_login(setup["rep"])
    client.get(reverse("entries:start", args=[setup["comp"].pk]))
    entry = Entry.objects.get()
    for a in athletes:
        client.post(reverse("entries:add_row", args=[entry.pk]), {"athlete": a.pk, "event": setup["run60"].pk})
    for row in entry.rows.all():
        client.post(reverse("entries:update_row", args=[entry.pk, row.pk]), {"seed_result": "7.20"})
    client.post(reverse("entries:confirm", args=[entry.pk]), {"agree": "1"})
    entry.refresh_from_db()
    assert entry.status == Entry.Status.SUBMITTED
    return entry


def test_sent_entry_is_locked_until_withdrawn_and_only_before_deadline(client, admin_client, setup):
    from datetime import timedelta

    from django.utils import timezone

    entry = _submit(client, setup, setup["athletes"][:1])
    a1 = setup["athletes"][1]
    # отправленная заявка не редактируется, на странице кнопка «Отозвать, чтобы изменить»
    client.post(reverse("entries:add_row", args=[entry.pk]), {"athlete": a1.pk, "event": setup["run60"].pk})
    assert not entry.rows.filter(athlete=a1).exists()
    page = client.get(reverse("entries:builder", args=[entry.pk])).content.decode()
    assert "Отозвать, чтобы изменить" in page and "не редактируется" in page
    # принятая тоже заблокирована
    admin_client.post(reverse("entries:organizer_entry", args=[entry.pk]), {"status": "accepted"})
    client.post(reverse("entries:add_row", args=[entry.pk]), {"athlete": a1.pk, "event": setup["run60"].pk})
    assert not entry.rows.filter(athlete=a1).exists()
    # отзыв открывает правку; после изменений заявка отправляется заново
    client.post(reverse("entries:withdraw", args=[entry.pk]))
    entry.refresh_from_db()
    assert entry.status == Entry.Status.WITHDRAWN
    client.post(reverse("entries:add_row", args=[entry.pk]), {"athlete": a1.pk, "event": setup["run60"].pk})
    row = entry.rows.get(athlete=a1)
    client.post(reverse("entries:update_row", args=[entry.pk, row.pk]), {"seed_result": "7.30"})
    client.post(reverse("entries:confirm", args=[entry.pk]), {"agree": "1"})
    entry.refresh_from_db()
    assert entry.status == Entry.Status.SUBMITTED and entry.rows.get(athlete=a1).status == EntryRow.Status.PENDING
    # после окончания срока подачи отозвать и править нельзя
    comp = setup["comp"]
    comp.entries_deadline = timezone.now() - timedelta(hours=1)
    comp.save()
    client.post(reverse("entries:withdraw", args=[entry.pk]))
    entry.refresh_from_db()
    assert entry.status == Entry.Status.SUBMITTED
    page = client.get(reverse("entries:builder", args=[entry.pk])).content.decode()
    assert "Отозвать, чтобы изменить" not in page


def test_rep_can_resubmit_after_withdraw(client, setup):
    entry = _submit(client, setup, setup["athletes"][:2])
    client.post(reverse("entries:withdraw", args=[entry.pk]))
    entry.refresh_from_db()
    assert entry.status == Entry.Status.WITHDRAWN
    page = client.get(reverse("entries:builder", args=[entry.pk])).content.decode()
    assert "Спортсмены организации" in page  # список спортсменов и редактирование доступны
    a = setup["athletes"][2]
    assert client.post(reverse("entries:add_row", args=[entry.pk]), {"athlete": a.pk, "event": setup["run60"].pk}).status_code == 200
    row = entry.rows.get(athlete=a)
    client.post(reverse("entries:update_row", args=[entry.pk, row.pk]), {"seed_result": "7.10"})
    response = client.post(reverse("entries:confirm", args=[entry.pk]), {"agree": "1"})
    entry.refresh_from_db()
    assert response.status_code == 302 and entry.status == Entry.Status.SUBMITTED
    # на странице соревнования и в «Моих заявках» путь к заявке виден
    detail = client.get(reverse("competitions:detail", args=[setup["comp"].pk])).content.decode()
    assert reverse("entries:builder", args=[entry.pk]) in detail
