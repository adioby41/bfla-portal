"""Кабинет организатора на сайте и правки спортсменов через федерацию."""

from datetime import date

import pytest
from django.contrib.auth import get_user_model
from django.urls import reverse

from apps.accounts.models import Organization, Profile, Region
from apps.athletes.models import Athlete, AthleteChangeRequest, SportsSchool
from apps.competitions.models import Competition, Discipline


@pytest.fixture
def users(db):
    User = get_user_model()
    org = Organization.objects.get(name="Брестская область")
    rep = User.objects.create_user("rep", password="x-test-123")
    Profile.objects.create(user=rep, organization=org)
    sec = User.objects.create_user("sec", password="x-test-123")
    Profile.objects.create(user=sec, role=Profile.Role.ORGANIZER)
    fed = User.objects.create_user("fed", password="x-test-123")
    Profile.objects.create(user=fed, role=Profile.Role.ADMIN)
    return {"rep": rep, "sec": sec, "fed": fed}


def test_federation_admin_creates_competition_and_program_on_site(client, users):
    client.force_login(users["fed"])
    assert client.get(reverse("competitions:manage")).status_code == 200
    response = client.post(reverse("competitions:manage_new"), {
        "name": "Кубок Бреста", "level": "cup", "season": "indoor", "city": "Брест", "start_date": "2027-02-20",
        "end_date": "2027-02-20", "entries_deadline": "2027-02-17T18:00", "published": "on", "team_limit": 3,
        "max_team_disciplines": 2, "max_team_relays": 1, "affiliation_mode": "region", "antidoping_blocks": "on",
    })
    comp = Competition.objects.get(name="Кубок Бреста")
    assert response.url == reverse("competitions:manage_program", args=[comp.pk])
    url = reverse("competitions:manage_program", args=[comp.pk])
    client.post(url, {"action": "add_group", "group-category": "SEN", "group-birth_year_to": 2007})
    group = comp.age_groups.get()
    client.post(url, {"action": "add_event", "event-discipline": Discipline.objects.get(code="run-60").pk,
                      "event-sex": "M", "event-age_group": group.pk, "event-day": "2027-02-20", "event-at": "11:30"})
    event = comp.events.get()
    assert event.start_at.astimezone().hour in (11, 8, 9)  # хранится в UTC
    page = client.get(url).content.decode()
    assert "60 м" in page
    client.post(reverse("competitions:manage_delete_event", args=[comp.pk, event.pk]))
    assert not comp.events.exists()
    client.post(reverse("competitions:manage_delete", args=[comp.pk]))
    assert not Competition.objects.filter(pk=comp.pk).exists()


def test_manage_closed_for_representative(client, users):
    client.force_login(users["rep"])
    assert client.get(reverse("competitions:manage")).status_code == 403
    assert client.get(reverse("athletes:review")).status_code == 403


def test_representative_proposes_and_federation_accepts(client, users):
    brest = Region.objects.get(name="Брестская")
    school = SportsSchool.objects.create(name="СДЮШОР №1", region=brest)
    athlete = Athlete.objects.create(last_name="Иваноф", first_name="Пётр", sex="M", birth_date=date(2008, 3, 5),
                                     region=brest)
    client.force_login(users["rep"])
    page = client.get(reverse("athletes:my")).content.decode()
    assert "Иваноф Пётр" in page
    url = reverse("athletes:propose", args=[athlete.pk])
    form = client.get(url).context["form"]
    data = {k: ("" if v is None else v) for k, v in form.initial.items() if k in AthleteChangeRequest.FIELDS}
    data.update({"last_name": "Иванов", "school": school.pk, "birth_date": "2008-03-05", "comment": "опечатка"})
    client.post(url, data)
    athlete.refresh_from_db()
    assert athlete.last_name == "Иваноф"  # до решения федерации карточка не меняется
    req = AthleteChangeRequest.objects.get()
    assert set(req.changes) == {"last_name", "school"}

    client.force_login(users["fed"])
    page = client.get(reverse("athletes:review")).content.decode()
    assert "Иваноф" in page and "Иванов" in page and "СДЮШОР №1" in page
    client.post(reverse("athletes:review_decide", args=[req.pk]), {"action": "accept"})
    athlete.refresh_from_db()
    assert (athlete.last_name, athlete.school) == ("Иванов", school)
    req.refresh_from_db()
    assert (req.status, req.reviewed_by) == ("accepted", users["fed"])


def test_federation_rejects(client, users):
    brest = Region.objects.get(name="Брестская")
    athlete = Athlete.objects.create(last_name="Петров", first_name="Олег", sex="M", birth_date=date(2005, 1, 1),
                                     region=brest)
    req = AthleteChangeRequest.objects.create(athlete=athlete, changes={
        "last_name": {"label": "фамилия", "old": "Петров", "new": "Пётров", "value": "Пётров"}})
    client.force_login(users["fed"])
    client.post(reverse("athletes:review_decide", args=[req.pk]), {"action": "reject", "comment": "в паспорте Петров"})
    athlete.refresh_from_db()
    req.refresh_from_db()
    assert athlete.last_name == "Петров" and (req.status, req.review_comment) == ("rejected", "в паспорте Петров")


def test_competition_image_in_calendar_and_header(client, users, settings, tmp_path):
    from io import BytesIO

    from django.core.files.uploadedfile import SimpleUploadedFile
    from PIL import Image

    settings.MEDIA_ROOT = tmp_path
    buf = BytesIO()
    Image.new("RGB", (32, 18), "red").save(buf, "PNG")
    comp = Competition.objects.create(name="Кубок с картинкой", city="Минск", start_date=date(2027, 2, 20),
                                      end_date=date(2027, 2, 20), entries_deadline="2027-02-17T18:00+03:00")
    client.force_login(users["fed"])
    data = {"name": comp.name, "level": "cup", "season": "outdoor", "city": "Минск", "start_date": "2027-02-20",
            "end_date": "2027-02-20", "entries_deadline": "2027-02-17T18:00", "published": "on", "team_limit": 3,
            "max_team_disciplines": 2, "max_team_relays": 1, "affiliation_mode": "region",
            "image": SimpleUploadedFile("cover.png", buf.getvalue(), content_type="image/png")}
    client.post(reverse("competitions:manage_edit", args=[comp.pk]), data)
    comp.refresh_from_db()
    assert comp.image.name.startswith("competitions/images/cover")
    # в календаре и шапке уменьшенная WebP-копия обложки
    assert comp.cover_url.endswith(".webp")
    assert comp.cover_url in client.get(reverse("competitions:home")).content.decode()
    assert comp.cover_url in client.get(reverse("competitions:detail", args=[comp.pk])).content.decode()
    # у соревнования без картинки в календаре и в шапке заглушка с логотипом
    plain = Competition.objects.create(name="Без картинки", city="Гомель", start_date=date(2027, 3, 1),
                                       end_date=date(2027, 3, 1), entries_deadline="2027-02-25T18:00+03:00")
    assert "cover-stub" in client.get(reverse("competitions:home")).content.decode()
    assert "cover-stub" in client.get(reverse("competitions:detail", args=[plain.pk])).content.decode()


def test_calendar_upcoming_and_past_tabs(client, db):
    from datetime import timedelta

    from django.utils import timezone

    today = timezone.localdate()
    Competition.objects.create(name="Будущее", city="Минск", start_date=today + timedelta(days=30),
                               end_date=today + timedelta(days=31), entries_deadline=timezone.now() + timedelta(days=20))
    for name, days in (("Прошлое А", 40), ("Прошлое Б", 400)):
        Competition.objects.create(name=name, city="Брест", start_date=today - timedelta(days=days),
                                   end_date=today - timedelta(days=days - 1),
                                   entries_deadline=timezone.now() - timedelta(days=days + 10))
    home = reverse("competitions:home")
    page = client.get(home).content.decode()
    assert "Будущее" in page and "Прошлое А" not in page
    assert "Ближайшие · 1" in page and "Прошедшие · 2" in page
    page = client.get(home, {"tab": "past"}).content.decode()
    assert "Прошлое А" in page and "Прошлое Б" in page and "Будущее" not in page
    assert "Завершено" in page
    page = client.get(home, {"tab": "past", "year": (today - timedelta(days=400)).year}).content.decode()
    assert "Прошлое Б" in page and "Прошлое А" not in page


# --- командные и личные соревнования ---------------------------------------------------------


@pytest.fixture
def personal(db):
    from datetime import timedelta

    from django.utils import timezone

    from apps.athletes.models import Athlete, AthleteDocument
    from apps.competitions.models import AgeGroup, CompetitionEvent

    comp = Competition.objects.create(name="Личное первенство", city="Минск", start_date=date(2027, 3, 5),
                                      end_date=date(2027, 3, 6), team_scoring=False, team_limit=1,
                                      entries_deadline=timezone.now() + timedelta(days=10))
    group = AgeGroup.objects.create(competition=comp, category="SEN", birth_year_to=2007)
    event = CompetitionEvent.objects.create(competition=comp, discipline=Discipline.objects.get(code="run-60"),
                                            age_group=group, sex="M")
    brest = Region.objects.get(name="Брестская")
    athletes = []
    for i in range(5):  # пятеро в одном виде от одной команды, при командном лимите 1 это было бы невозможно
        a = Athlete.objects.create(last_name=f"Бегун{i}", first_name="Иван", sex="M", birth_date=date(2000, 1, 1 + i),
                                   region=brest, coaches_text="Иванов И.И.")
        for kind in ("license", "nada"):
            AthleteDocument.objects.create(athlete=a, kind=kind, valid_until=date(2027, 12, 31))
        athletes.append(a)
    user = get_user_model().objects.create_user("rep2", password="x-test-123")
    Profile.objects.create(user=user, organization=Organization.objects.get(name="Брестская область"))
    return {"comp": comp, "event": event, "athletes": athletes, "user": user}


def test_personal_competition_has_no_limits_and_no_team_participation(client, personal):
    from apps.entries.models import Entry

    comp, event = personal["comp"], personal["event"]
    client.force_login(personal["user"])
    client.get(reverse("entries:start", args=[comp.pk]))
    entry = Entry.objects.get()
    for a in personal["athletes"]:
        client.post(reverse("entries:add_row", args=[entry.pk]), {"athlete": a.pk, "event": event.pk})
    rows = list(entry.rows.all())
    assert len(rows) == 5 and {r.participation for r in rows} == {"l"}  # все лично, без «к»
    for row in rows:
        client.post(reverse("entries:update_row", args=[entry.pk, row.pk]), {"seed_result": "7.50"})
    page = client.get(reverse("entries:builder", args=[entry.pk])).content.decode()
    assert "Личное соревнование" in page and "из 1" not in page and "командный зачёт" not in page.split("<tbody")[0]
    assert "Ошибок" in page
    response = client.post(reverse("entries:confirm", args=[entry.pk]), {"agree": "1"})
    assert response.url == reverse("entries:sent", args=[entry.pk])  # лимит 1 в личном не работает


def test_team_participation_is_an_error_in_personal_competition(personal):
    from apps.entries.services import validation as v

    rules = v.CompetitionRules(start_date=date(2027, 3, 5), deadline=__import__("datetime").datetime(2027, 3, 1),
                               team_scoring=False)
    athlete = v.AthleteInfo(id=1, sex="M", birth_date=date(2000, 1, 1), documents=[
        v.DocInfo("license", None, date(2027, 12, 31)), v.DocInfo("nada", None, date(2027, 12, 31))])
    event = v.EventInfo(id=1, name="60 м", sex="M", age_group=v.AgeGroupInfo("SEN", None, 2007))
    row = v.RowInfo(id=1, athlete_id=1, event_id=1, participation=v.K, organization_id=1, seed_result="7.00")
    issues = v.validate_entry([row], {1: athlete}, {1: event}, rules, __import__("datetime").datetime(2027, 2, 1))
    assert [i.code for i in issues] == ["no_team"]
    row.participation = v.L
    assert v.validate_entry([row], {1: athlete}, {1: event}, rules, __import__("datetime").datetime(2027, 2, 1)) == []


def test_team_scoring_switch_in_organizer_form_and_excel(client, users, db):
    from apps.competitions.services import import_excel
    from tests.test_round2 import _xlsx

    client.force_login(users["fed"])
    page = client.get(reverse("competitions:manage_new")).content.decode()
    assert 'name="team_scoring"' in page
    # файл с новым столбцом и старый файл без него
    new = import_excel.parse_competitions(_xlsx({"Соревнования": [
        import_excel.COMPETITION_HEADER,
        ["Личный турнир", "Кубок", "Стадион", "Гомель", "", "20.02.2027", "20.02.2027", "", "17.02.2027 18:00",
         "Область", "", "", "", "Нет"]]}))
    assert new.errors == [] and new.rows[0]["team_scoring"] is False
    old = import_excel.parse_competitions(_xlsx({"Соревнования": [
        import_excel.COMPETITION_HEADER[:-1],
        ["Командный турнир", "Кубок", "Стадион", "Гомель", "", "20.02.2027", "20.02.2027", "", "17.02.2027 18:00",
         "Область", "", "", ""]]}))
    assert old.errors == [] and old.rows[0]["team_scoring"] is True


def test_excel_upload_rejects_team_participation_in_personal(client, personal):
    import openpyxl
    from io import BytesIO

    from django.core.files.uploadedfile import SimpleUploadedFile

    from apps.entries.models import Entry

    client.force_login(personal["user"])
    client.get(reverse("entries:start", args=[personal["comp"].pk]))
    entry = Entry.objects.get()
    wb = openpyxl.load_workbook(BytesIO(client.get(reverse("entries:template", args=[entry.pk])).content))
    ws = wb["Заявка"]
    ws.append(["Бегун0 Иван, 01.01.2000", "60 м М Взрослые", "7.5", "к"])
    buf = BytesIO()
    wb.save(buf)
    page = client.post(reverse("entries:upload", args=[entry.pk]),
                       {"file": SimpleUploadedFile("z.xlsx", buf.getvalue())}, follow=True).content.decode()
    assert "нет командного зачёта" in page and not entry.rows.exists()


def test_secretary_cannot_create_or_change_competitions(client, users):
    from apps.competitions.models import Competition

    competition = Competition.objects.create(name="Чужое", city="Минск", season="outdoor", start_date="2027-01-10",
                                             end_date="2027-01-10", entries_deadline="2027-01-01T00:00:00Z")
    client.force_login(users["sec"])
    page = client.get(reverse("competitions:manage")).content.decode()
    assert "Создать соревнование" not in page and "Загрузить мероприятия" not in page
    assert "Настройки</a>" not in page and "Программа</a>" not in page
    assert "Заявки</a>" in page and "Старт</a>" not in page  # одна кнопка: «Заявки», «Старт» после окончательных заявок
    for name, args in [("competitions:manage_new", []), ("competitions:manage_edit", [competition.pk]),
                       ("competitions:manage_program", [competition.pk]), ("competitions:manage_template", [])]:
        assert client.get(reverse(name, args=args)).status_code == 403, name
    assert client.post(reverse("competitions:manage_delete", args=[competition.pk])).status_code == 403
    assert client.post(reverse("competitions:manage"), {"file": __import__("io").BytesIO(b"x")}).status_code in (200, 403)
    assert Competition.objects.filter(pk=competition.pk).exists()
