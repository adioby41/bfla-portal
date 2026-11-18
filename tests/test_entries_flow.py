"""Сквозной сценарий заявки через вьюхи: представитель, права, отправка, организатор."""

from datetime import date, datetime, timedelta
from io import BytesIO

import openpyxl
import pytest
from django.contrib.auth import get_user_model
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import Organization, Profile, Region
from apps.athletes.models import Athlete, AthleteDocument
from apps.competitions.models import AgeGroup, Competition, CompetitionEvent, Discipline
from apps.entries.models import Entry, EntryRow


@pytest.fixture
def setup(db):
    now = timezone.now()
    comp = Competition.objects.create(
        name="Тестовый чемпионат", city="Минск", start_date=date(2027, 1, 14), end_date=date(2027, 1, 16),
        entries_deadline=now + timedelta(days=10),
    )
    u18 = AgeGroup.objects.create(competition=comp, category="U18", birth_year_from=2010, birth_year_to=2011)
    run60 = CompetitionEvent.objects.create(competition=comp, discipline=Discipline.objects.get(code="run-60"),
                                            age_group=u18, sex="M")
    lj = CompetitionEvent.objects.create(competition=comp, discipline=Discipline.objects.get(code="long-jump"),
                                         age_group=u18, sex="M")
    brest_region = Region.objects.get(name="Брестская")
    brest = Organization.objects.get(name="Брестская область")
    gomel = Organization.objects.get(name="Гомельская область")
    athletes = []
    for i in range(4):
        a = Athlete.objects.create(last_name=f"Бегун{i}", first_name="Иван", sex="M", birth_date=date(2010, 3, 1 + i),
                                   region=brest_region, coaches_text="Тренеров И.И.")
        for kind in ("license", "nada"):
            AthleteDocument.objects.create(athlete=a, kind=kind, valid_until=date(2027, 12, 31))
        athletes.append(a)
    User = get_user_model()
    rep = User.objects.create_user("brest", password="test-pass-123")
    Profile.objects.create(user=rep, organization=brest)
    other = User.objects.create_user("gomel", password="test-pass-123")
    Profile.objects.create(user=other, organization=gomel)
    return {"comp": comp, "run60": run60, "lj": lj, "athletes": athletes, "rep": rep, "other": other}


def test_calendar_and_detail_pages(client, setup):
    response = client.get(reverse("competitions:home"))
    assert "Тестовый чемпионат" in response.content.decode()
    for tab in ("info", "program", "entered"):
        assert client.get(reverse("competitions:detail", args=[setup["comp"].pk]), {"tab": tab}).status_code == 200


def test_representative_builds_and_submits_entry(client, setup):
    client.force_login(setup["rep"])
    response = client.get(reverse("entries:start", args=[setup["comp"].pk]))
    entry = Entry.objects.get()
    assert response.url == reverse("entries:builder", args=[entry.pk])
    assert client.get(response.url).status_code == 200

    a0 = setup["athletes"][0]
    pick = client.get(reverse("entries:pick", args=[entry.pk, a0.pk]))
    assert "60 м" in pick.content.decode()

    for a in setup["athletes"]:
        client.post(reverse("entries:add_row", args=[entry.pk]), {"athlete": a.pk, "event": setup["run60"].pk})
    rows = list(entry.rows.order_by("id"))
    # Четвёртый в виде автоматически идёт лично: места в команде кончились
    assert [r.participation for r in rows] == ["k", "k", "k", "l"]

    response = client.post(reverse("entries:update_row", args=[entry.pk, rows[0].pk]), {"seed_result": "7,1,2"})
    assert "Неверный формат результата" in response.content.decode()
    response = client.post(reverse("entries:update_row", args=[entry.pk, rows[0].pk]), {"seed_result": "67"})
    assert "Проверьте результат" in response.content.decode()
    client.post(reverse("entries:update_row", args=[entry.pk, rows[0].pk]), {"seed_result": "7,12"})
    response = client.post(reverse("entries:confirm", args=[entry.pk]), {"agree": "1"})
    assert response.status_code == 200  # у остальных строк нет заявочного результата
    for row in rows[1:]:
        client.post(reverse("entries:update_row", args=[entry.pk, row.pk]), {"seed_result": "7.30"})
    rows[0].refresh_from_db()
    assert rows[0].seed_result == "7.12"
    assert str(rows[0].seed_value) == "7.120"

    response = client.post(reverse("entries:confirm", args=[entry.pk]), {"agree": "1"})
    assert response.url == reverse("entries:sent", args=[entry.pk])
    entry.refresh_from_db()
    assert entry.status == Entry.Status.SUBMITTED


def test_errors_block_submit(client, setup):
    client.force_login(setup["rep"])
    client.get(reverse("entries:start", args=[setup["comp"].pk]))
    entry = Entry.objects.get()
    a0 = setup["athletes"][0]
    a0.documents.filter(kind="license").delete()
    client.post(reverse("entries:add_row", args=[entry.pk]), {"athlete": a0.pk, "event": setup["run60"].pk})
    response = client.post(reverse("entries:confirm", args=[entry.pk]), {"agree": "1"})
    assert response.status_code == 200
    entry.refresh_from_db()
    assert entry.status == Entry.Status.DRAFT


def test_other_organization_cannot_open_entry(client, setup):
    client.force_login(setup["rep"])
    client.get(reverse("entries:start", args=[setup["comp"].pk]))
    entry = Entry.objects.get()
    client.force_login(setup["other"])
    assert client.get(reverse("entries:builder", args=[entry.pk])).status_code == 403
    # и не может добавить чужого спортсмена в свою заявку
    client.get(reverse("entries:start", args=[setup["comp"].pk]))
    own = Entry.objects.get(organization__name="Гомельская область")
    response = client.post(reverse("entries:add_row", args=[own.pk]),
                           {"athlete": setup["athletes"][0].pk, "event": setup["run60"].pk})
    assert response.status_code == 404
    assert client.get(reverse("entries:organizer", args=[setup["comp"].pk])).status_code == 403


def test_after_deadline_only_organizer_adds_or_replaces(client, admin_client, setup):
    comp = setup["comp"]
    client.force_login(setup["rep"])
    client.get(reverse("entries:start", args=[comp.pk]))
    entry = Entry.objects.get()
    a0, a1, a2 = setup["athletes"][:3]
    client.post(reverse("entries:add_row", args=[entry.pk]), {"athlete": a0.pk, "event": setup["run60"].pk})
    client.post(reverse("entries:update_row", args=[entry.pk, entry.rows.get().pk]), {"seed_result": "7.20"})
    client.post(reverse("entries:confirm", args=[entry.pk]), {"agree": "1"})
    entry.refresh_from_db()
    assert entry.was_submitted
    comp.entries_deadline = timezone.now() - timedelta(hours=1)
    comp.save()
    row = entry.rows.get()

    # команда после дедлайна ничего не меняет
    assert client.post(reverse("entries:add_row", args=[entry.pk]),
                       {"athlete": a1.pk, "event": setup["lj"].pk}).status_code == 403
    assert client.post(reverse("entries:replace_row", args=[entry.pk, row.pk]), {"athlete": a1.pk}).status_code == 403
    client.post(reverse("entries:delete_row", args=[entry.pk, row.pk]))
    row.refresh_from_db()
    assert row.status != EntryRow.Status.REMOVED
    page = client.get(reverse("entries:builder", args=[entry.pk])).content.decode()
    assert "только через администратора федерации" in page and "Заменить" not in page
    # после закрытия: красная пометка в шапке, нет списка спортсменов слева и кнопки отправки
    assert 'class="badge closed">Заявка закрыта' in page
    assert "Спортсмены организации" not in page and "Отправить изменения" not in page

    # организатор меняет и дозаявляет, строки сразу в заявке
    admin_client.post(reverse("entries:replace_row", args=[entry.pk, row.pk]), {"athlete": a1.pk})
    row.refresh_from_db()
    assert row.status == EntryRow.Status.REPLACED
    new = entry.rows.get(replaces=row)
    assert (new.athlete, new.event, new.status) == (a1, setup["run60"], EntryRow.Status.PENDING)
    admin_client.post(reverse("entries:add_row", args=[entry.pk]), {"athlete": a2.pk, "event": setup["run60"].pk})
    extra = entry.rows.get(athlete=a2)
    assert extra.status == EntryRow.Status.PENDING and not extra.added_after_submit
    assert {r.athlete for r in EntryRow.entered(comp)} == {a1, a2}

def test_organizer_sees_entries_and_exports_excel(admin_client, client, setup):
    client.force_login(setup["rep"])
    client.get(reverse("entries:start", args=[setup["comp"].pk]))
    entry = Entry.objects.get()
    client.post(reverse("entries:add_row", args=[entry.pk]), {"athlete": setup["athletes"][0].pk,
                                                              "event": setup["run60"].pk})
    client.post(reverse("entries:update_row", args=[entry.pk, entry.rows.get().pk]), {"seed_result": "7.20"})
    client.post(reverse("entries:confirm", args=[entry.pk]), {"agree": "1"})

    page = admin_client.get(reverse("entries:organizer", args=[setup["comp"].pk]))
    assert "Брестская область" in page.content.decode()
    row = entry.rows.get()
    assert "Причина отклонения" not in page.content.decode()  # решений по отдельным строкам больше нет
    assert all(b in page.content.decode() for b in ("Принять", "Отклонить", "Вернуть"))
    row.status = "pending"
    row.save()
    # Excel окончательной заявки доступен, когда сформированы окончательные заявки всех команд
    blocked = admin_client.get(reverse("entries:organizer_export", args=[setup["comp"].pk]))
    assert blocked.status_code == 302
    entry.status, entry.final_at = "accepted", timezone.now()
    entry.save()
    response = admin_client.get(reverse("entries:organizer_export", args=[setup["comp"].pk]))
    ws = openpyxl.load_workbook(BytesIO(response.content)).active
    assert ws["A1"].value == "Пол"
    assert [c.value for c in ws[2]][:2] == ["м", 60]
    assert ws["C2"].value == "Бегун0 Иван"
    assert [c.value for c in ws[1]] == ["Пол", "Вид", "Фамилия, имя", "Name of athlete", "Дата рождения",
                                        "Принадлежность", "Заявочный результат", "Участие", "Тренер"]
    assert (ws["F2"].value, ws["H2"].value) == ("Брестская", "к")


def test_rows_added_after_submit_are_not_entered_until_resent(client, setup):
    client.force_login(setup["rep"])
    client.get(reverse("entries:start", args=[setup["comp"].pk]))
    entry = Entry.objects.get()
    a0, a1 = setup["athletes"][:2]
    client.post(reverse("entries:add_row", args=[entry.pk]), {"athlete": a0.pk, "event": setup["run60"].pk})
    client.post(reverse("entries:update_row", args=[entry.pk, entry.rows.get().pk]), {"seed_result": "7.20"})
    client.post(reverse("entries:confirm", args=[entry.pk]), {"agree": "1"})
    # отправленную заявку нельзя править, пока её не отозвали
    client.post(reverse("entries:add_row", args=[entry.pk]), {"athlete": a1.pk, "event": setup["run60"].pk})
    assert not entry.rows.filter(athlete=a1).exists()
    client.post(reverse("entries:withdraw", args=[entry.pk]))
    client.post(reverse("entries:add_row", args=[entry.pk]), {"athlete": a1.pk, "event": setup["run60"].pk})
    page = client.get(reverse("entries:builder", args=[entry.pk])).content.decode()
    assert "Не отправлена" in page
    new = entry.rows.get(athlete=a1)
    client.post(reverse("entries:update_row", args=[entry.pk, new.pk]), {"seed_result": "7.40"})
    client.post(reverse("entries:confirm", args=[entry.pk]), {"agree": "1"})
    assert EntryRow.entered(setup["comp"]).count() == 2


def test_late_row_accepted_by_secretary_is_not_an_error(client, setup):
    from apps.entries.services import checks
    from apps.entries.services import validation as v

    comp = setup["comp"]
    client.force_login(setup["rep"])
    client.get(reverse("entries:start", args=[comp.pk]))
    entry = Entry.objects.get()
    client.post(reverse("entries:add_row", args=[entry.pk]), {"athlete": setup["athletes"][0].pk,
                                                              "event": setup["run60"].pk})
    row = entry.rows.get()
    row.added_after_submit = True
    row.save()
    comp.entries_deadline = timezone.now() - timedelta(hours=1)
    comp.save()
    codes = lambda: {i.code for i in checks.entry_issues(entry).get(row.pk, []) if i.level == v.ERROR}  # noqa: E731
    assert "deadline" in codes()
    row.status = EntryRow.Status.ACCEPTED
    row.save()
    assert "deadline" not in codes()


def test_old_results_address_redirects(admin_client, setup):
    event = setup["run60"]
    response = admin_client.get(f"/start/event/{event.pk}/results/")
    assert response.status_code == 301 and response["Location"] == reverse("protocols:results", args=[event.pk])
