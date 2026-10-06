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


def test_secretary_creates_competition_and_program_on_site(client, users):
    client.force_login(users["sec"])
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
    client.force_login(users["sec"])
    data = {"name": comp.name, "level": "cup", "season": "outdoor", "city": "Минск", "start_date": "2027-02-20",
            "end_date": "2027-02-20", "entries_deadline": "2027-02-17T18:00", "published": "on", "team_limit": 3,
            "max_team_disciplines": 2, "max_team_relays": 1, "affiliation_mode": "region",
            "image": SimpleUploadedFile("cover.png", buf.getvalue(), content_type="image/png")}
    client.post(reverse("competitions:manage_edit", args=[comp.pk]), data)
    comp.refresh_from_db()
    assert comp.image.name.startswith("competitions/images/cover")
    assert comp.image.url in client.get(reverse("competitions:home")).content.decode()
    assert comp.image.url in client.get(reverse("competitions:detail", args=[comp.pk])).content.decode()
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
