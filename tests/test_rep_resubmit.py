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


def test_rep_can_add_athlete_after_submit_and_after_accept(client, admin_client, setup):
    entry = _submit(client, setup, setup["athletes"][:1])
    a1 = setup["athletes"][1]
    # после отправки дозаявка уходит в черновик и подаётся изменениями
    client.post(reverse("entries:add_row", args=[entry.pk]), {"athlete": a1.pk, "event": setup["run60"].pk})
    assert entry.rows.filter(athlete=a1).exists()
    row = entry.rows.get(athlete=a1)
    client.post(reverse("entries:update_row", args=[entry.pk, row.pk]), {"seed_result": "7.30"})
    client.post(reverse("entries:confirm", args=[entry.pk]), {"agree": "1"})
    assert entry.rows.get(athlete=a1).status == EntryRow.Status.PENDING

    # секретарь принял предварительную заявку: пока идёт приём, представитель всё равно может дозаявить
    admin_client.post(reverse("entries:organizer_entry", args=[entry.pk]), {"status": "accepted"})
    a2 = setup["athletes"][2]
    response = client.post(reverse("entries:add_row", args=[entry.pk]), {"athlete": a2.pk, "event": setup["run60"].pk})
    assert response.status_code == 200 and entry.rows.filter(athlete=a2).exists()
    row = entry.rows.get(athlete=a2)
    client.post(reverse("entries:update_row", args=[entry.pk, row.pk]), {"seed_result": "7.40"})
    client.post(reverse("entries:confirm", args=[entry.pk]), {"agree": "1"})
    entry.refresh_from_db()
    assert entry.status == Entry.Status.SUBMITTED  # изменения возвращают заявку на проверку секретарю
    assert entry.rows.get(athlete=a2).status == EntryRow.Status.PENDING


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
