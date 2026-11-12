"""Секретари по соревнованиям: назначенный ведёт только своё, без назначения работает любой организатор."""

import pytest
from django.contrib.auth import get_user_model
from django.urls import reverse

from apps.accounts.models import Profile
from apps.accounts.roles import allowed_secretary, can_manage, competition_of, managed_competitions
from apps.competitions.models import Competition
from apps.entries.models import Entry
from apps.protocols.models import Heat
from tests.test_entries_flow import setup  # noqa: F401
from tests.test_rep_resubmit import _submit
from tests.test_start_lists import comp  # noqa: F401


def test_rule():
    assert allowed_secretary(True, False, 1, [2])            # администратор федерации везде
    assert not allowed_secretary(False, False, 1, [])        # представитель нигде
    assert allowed_secretary(False, True, 1, [])             # секретари не назначены: любой организатор
    assert allowed_secretary(False, True, 1, [1, 2])
    assert not allowed_secretary(False, True, 3, [1, 2])


@pytest.fixture
def secretaries(db):
    User = get_user_model()
    users = []
    for name in ("sec1", "sec2"):
        user = User.objects.create_user(name, password="test-pass-123")
        Profile.objects.create(user=user, role=Profile.Role.ORGANIZER)
        users.append(user)
    return users


def test_assigned_secretary_only(client, admin_client, comp, secretaries):
    sec1, sec2 = secretaries
    admin_client.post(reverse("protocols:build", args=[comp.pk]))
    event = comp.events.get(discipline__code="run-60")
    heat = Heat.objects.filter(event=event).first()
    assert competition_of(heat) == comp and competition_of(event) == comp
    pages = [reverse("protocols:start", args=[comp.pk]), reverse("protocols:event", args=[event.pk]),
             reverse("entries:organizer", args=[comp.pk]), reverse("protocols:results", args=[event.pk])]

    client.force_login(sec2)
    assert all(client.get(url).status_code == 200 for url in pages)      # никто не назначен: работает любой
    comp.secretaries.add(sec1)
    assert [client.get(url).status_code for url in pages] == [403] * len(pages)
    assert client.post(reverse("protocols:build", args=[comp.pk])).status_code == 403
    assert not can_manage(sec2, event) and can_manage(sec1, heat)
    client.force_login(sec1)
    assert all(client.get(url).status_code == 200 for url in pages)
    assert all(admin_client.get(url).status_code == 200 for url in pages)

    other = Competition.objects.create(name="Другое", start_date=comp.start_date, end_date=comp.end_date,
                                       entries_open_at=comp.entries_open_at, entries_deadline=comp.entries_deadline)
    assert set(managed_competitions(sec2, Competition.objects.all())) == {other}
    assert set(managed_competitions(sec1, Competition.objects.all())) == {comp, other}
    page = client.get(reverse("competitions:manage")).content.decode()
    client.force_login(sec2)
    assert comp.name not in client.get(reverse("competitions:manage")).content.decode() and comp.name in page


def test_foreign_secretary_cannot_decide_entry(client, admin_client, setup, secretaries):
    sec1, sec2 = secretaries
    entry = _submit(client, setup, setup["athletes"][:1])
    setup["comp"].secretaries.add(sec1)
    client.force_login(sec2)
    assert client.post(reverse("entries:organizer_entry", args=[entry.pk]), {"status": "returned"}).status_code == 403
    assert client.get(reverse("entries:builder", args=[entry.pk])).status_code == 403
    entry.refresh_from_db()
    assert entry.status == Entry.Status.SUBMITTED
    client.force_login(sec1)
    client.post(reverse("entries:organizer_entry", args=[entry.pk]), {"status": "returned"})
    entry.refresh_from_db()
    assert entry.status == Entry.Status.RETURNED


def test_admin_assigns_secretaries_in_settings(admin_client, client, comp, secretaries):
    page = admin_client.get(reverse("competitions:manage_edit", args=[comp.pk])).content.decode()
    assert "sec1" in page and "sec2" in page
    client.force_login(secretaries[0])
    assert client.get(reverse("competitions:manage_edit", args=[comp.pk])).status_code == 403


def test_secretary_forms_start_only_once(client, admin_client, comp, secretaries):
    from apps.protocols.models import HeatEntry

    sec1, _ = secretaries
    comp.secretaries.add(sec1)
    client.force_login(sec1)
    build = reverse("protocols:build", args=[comp.pk])
    overview = reverse("protocols:start", args=[comp.pk])
    assert "Сформировать старт<" in client.get(overview).content.decode()
    client.post(build)
    lanes = lambda: list(HeatEntry.objects.order_by("pk").values_list("pk", "heat_id", "position"))  # noqa: E731
    before = lanes()
    assert before
    page = client.get(overview).content.decode()
    assert "Старт сформирован" in page and "Сформировать старт<" not in page
    client.post(build)
    assert lanes() == before                                             # второе нажатие ничего не трогает
    event = comp.events.get(discipline__code="long-jump")
    Heat.objects.filter(event=event).delete()
    assert "Сформировать недостающие виды (1)" in client.get(overview).content.decode()
    client.post(build)
    assert Heat.objects.filter(event=event).exists()
    kept = set(Heat.objects.exclude(event=event).values_list("pk", flat=True))
    assert [r for r in lanes() if r[1] in kept] == [r for r in before if r[1] in kept]   # готовые забеги на месте
    assert "Сформировать старт заново" in admin_client.get(overview).content.decode()
