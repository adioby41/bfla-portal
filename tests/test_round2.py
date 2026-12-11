"""Правки после проверки: тренеры, шаблон заявки Excel, загрузка мероприятий, публичные страницы."""

from datetime import date, timedelta
from io import BytesIO

import openpyxl
import pytest
from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import Organization, Profile, Region
from apps.athletes.models import Athlete, AthleteDocument, Coach, PersonalBest
from apps.athletes.services.athletes_db import link_coaches
from apps.athletes.services.coaches import split_coaches
from apps.competitions.models import AgeGroup, Competition, CompetitionEvent, Discipline
from apps.competitions.services import import_excel
from apps.entries.models import Entry, EntryRow


@pytest.mark.parametrize(
    "text, expected",
    [
        ("Кунац Л.В., Кунац Д.А.", [("Кунац", "Л", "В"), ("Кунац", "Д", "А")]),
        ("ДавыдькоС.Л,АртемьевЛ.А", [("Давыдько", "С", "Л"), ("Артемьев", "Л", "А")]),
        ("Лустач Т.Л.Шпак А.Г. ", [("Лустач", "Т", "Л"), ("Шпак", "А", "Г")]),
        ("Сокол И.В.-Мингазет Г.Д., Сафронникова", [("Сокол", "И", "В"), ("Мингазет", "Г", "Д"),
                                                    ("Сафронникова", "", "")]),
        ("", []),
    ],
)
def test_split_coaches(text, expected):
    assert split_coaches(text) == expected


@pytest.fixture
def world(db):
    tz = timezone.get_current_timezone()
    comp = Competition.objects.create(name="Тест", city="Минск", season="indoor", start_date=date(2027, 1, 14),
                                      end_date=date(2027, 1, 16), entries_deadline=timezone.now() + timedelta(days=5))
    sen = AgeGroup.objects.create(competition=comp, category="SEN", birth_year_to=2007)
    run60 = CompetitionEvent.objects.create(competition=comp, discipline=Discipline.objects.get(code="run-60"),
                                            age_group=sen, sex="M")
    brest = Region.objects.get(name="Брестская")
    a = Athlete.objects.create(last_name="Иванов", first_name="Пётр", sex="M", birth_date=date(2000, 5, 1),
                               region=brest, coaches_text="Кунац Л.В., Шпак А.Г.")
    for kind in ("license", "nada"):
        AthleteDocument.objects.create(athlete=a, kind=kind, valid_until=date(2027, 12, 31))
    PersonalBest.objects.create(athlete=a, discipline=run60.discipline, result="6.95",
                                date=date(2026, 2, 1), competition="ЧРБ")
    user = get_user_model().objects.create_user("rep", password="x-test-123")
    Profile.objects.create(user=user, organization=Organization.objects.get(name="Брестская область"))
    return {"comp": comp, "run60": run60, "athlete": a, "user": user, "tz": tz}


def test_link_coaches_and_public_pages(client, world):
    a = world["athlete"]
    assert link_coaches(a) == 2
    assert link_coaches(a) == 0
    coach = Coach.objects.get(last_name="Кунац")
    page = client.get(reverse("athletes:detail", args=[a.pk])).content.decode()
    assert "Иванов Пётр" in page and "2000 г.р." in page and "01.05.2000" not in page  # дата рождения не публична
    assert "6.95" in page and "Кунац Л.В." in page
    page = client.get(reverse("athletes:coach", args=[coach.pk])).content.decode()
    assert "Иванов Пётр" in page
    page = client.get(reverse("athletes:registry"), {"q": "иванов"}).content.decode()
    assert "Иванов Пётр" in page
    assert client.get(reverse("athletes:coaches")).status_code == 200


def _upload(client, entry, rows):
    wb = openpyxl.load_workbook(BytesIO(client.get(reverse("entries:template", args=[entry.pk])).content))
    ws = wb["Заявка"]
    start = 2 + entry.active_rows().count()  # шаблон уже содержит строки заявки
    for r, row in enumerate(rows, start=start):
        for c, value in enumerate(row, start=1):
            ws.cell(r, c, value)
    buf = BytesIO()
    wb.save(buf)
    file = SimpleUploadedFile("z.xlsx", buf.getvalue())
    return client.post(reverse("entries:upload", args=[entry.pk]), {"file": file}, follow=True)


def test_entry_excel_template_roundtrip(client, world):
    client.force_login(world["user"])
    client.get(reverse("entries:start", args=[world["comp"].pk]))
    entry = Entry.objects.get()
    wb = openpyxl.load_workbook(BytesIO(client.get(reverse("entries:template", args=[entry.pk])).content))
    lists = wb["Списки"]
    assert (lists["A1"].value, lists["B1"].value) == ("Иванов Пётр, 01.05.2000", "M")
    assert lists["C1"].value == "60 м М" and lists["D1"].value is None  # женских видов нет
    assert [c.value for c in wb["Заявка"][1]] == ["Спортсмен", "Вид", "Заявочный результат", "Участие"]
    formulas = [dv.formula1 for dv in wb["Заявка"].data_validations.dataValidation]
    assert any("INDIRECT" in f and "events_" in f for f in formulas)  # вид зависит от пола спортсмена
    assert "events_M" in wb.defined_names

    response = _upload(client, entry, [
        ["Иванов Пётр, 01.05.2000", "60 м М Взрослые", "7,1", "к"],
        ["Петров Олег, 01.01.2001", "60 м М Взрослые", "7.2", "к"],
        ["Иванов Пётр, 01.05.2000", "60 м Ж Взрослые", "7.2", "х"],
    ])
    page = response.content.decode()
    row = entry.rows.get()
    assert (row.seed_result, row.participation, row.status) == ("7.10", "k", "draft")
    assert "Строка 3: спортсмена «Петров Олег, 01.01.2001» нет в базе организации" in page
    assert "Строка 4:" in page and "участие должно быть" in page

    # повторная загрузка обновляет, а не дублирует
    _upload(client, entry, [["Иванов Пётр, 01.05.2000", "60 м М Взрослые", "7.05", "л"]])
    row = entry.rows.get()
    assert (row.seed_result, row.participation) == ("7.05", "l")


def test_entered_tab_grouped_with_pb(client, world):
    comp = world["comp"]
    entry = Entry.objects.create(competition=comp, organization=Organization.objects.get(name="Брестская область"),
                                 status="submitted")
    EntryRow.objects.create(entry=entry, athlete=world["athlete"], event=world["run60"], seed_result="7.00",
                            status="pending")
    comp.entries_deadline = timezone.now() - timedelta(hours=1)
    comp.save()
    page = client.get(reverse("competitions:detail", args=[comp.pk]), {"tab": "entered"}).content.decode()
    assert "60 м М" in page and "Взрослые" not in page.split("Заявленные")[-1][:600] and "Иванов Пётр" in page and "6.95" in page


def _xlsx(sheets: dict[str, list[list]]) -> bytes:
    wb = openpyxl.Workbook()
    wb.remove(wb.active)
    for title, rows in sheets.items():
        ws = wb.create_sheet(title)
        for row in rows:
            ws.append(row)
    buf = BytesIO()
    wb.save(buf)
    return buf.getvalue()


def test_parse_competitions_file():
    content = _xlsx({"Соревнования": [
        import_excel.COMPETITION_HEADER,
        ["Кубок Гомеля", "Кубок", "Манеж", "Гомель", "манеж", "20.02.2027", "21.02.2027", "", "17.02.2027 18:00",
         "Спортивная школа", 1, "", ""],
        ["", "Турнир", "Луна", "", "", "xx", "", "", "", "", "", "", ""],
    ]})
    parsed = import_excel.parse_competitions(content)
    assert parsed.rows[0]["level"] == "cup" and parsed.rows[0]["affiliation_mode"] == "school"
    assert parsed.rows[0]["team_limit"] == 1 and parsed.rows[0]["max_team_disciplines"] == 2
    assert parsed.errors[0].startswith("Строка 3:") and "нет названия" in parsed.errors[0]


@pytest.mark.django_db
def test_admin_two_stage_import(admin_client):
    content = _xlsx({"Соревнования": [
        import_excel.COMPETITION_HEADER,
        ["Кубок Гомеля", "Кубок", "Манеж", "Гомель", "манеж", "20.02.2027", "21.02.2027", "", "17.02.2027 18:00",
         "Область", "", "", ""],
    ]})
    url = reverse("admin:competitions_import")
    assert admin_client.get(url).status_code == 200
    assert admin_client.get(reverse("admin:competitions_import_template")).status_code == 200
    admin_client.post(url, {"file": SimpleUploadedFile("c.xlsx", content)})
    comp = Competition.objects.get(name="Кубок Гомеля")
    assert timezone.localtime(comp.entries_deadline).hour == 18 and comp.city == "Гомель"

    program = _xlsx({
        "Группы": [import_excel.GROUPS_HEADER, ["U18", 2010, 2011], ["Взрослые", "", 2007]],
        "Программа": [import_excel.PROGRAM_HEADER, ["20.02.2027", "10:00", "60 м", "м", "Взрослые", "", ""],
                      ["20.02.2027", "11:30", "Прыжок в длину", "ж", "U18", 2, "5.20"]],
    })
    admin_client.post(reverse("admin:competitions_program", args=[comp.pk]),
                      {"file": SimpleUploadedFile("p.xlsx", program)})
    assert comp.age_groups.count() == 2
    lj = comp.events.get(discipline__code="long-jump")
    assert (lj.sex, lj.team_limit, lj.standard, timezone.localtime(lj.start_at).hour) == ("F", 2, "5.20", 11)

    bad = _xlsx({"Группы": [import_excel.GROUPS_HEADER, ["U18", 2010, 2011]],
                 "Программа": [import_excel.PROGRAM_HEADER, ["20.02.2027", "10:00", "Бег в мешках", "м", "U20", "", ""]]})
    page = admin_client.post(reverse("admin:competitions_program", args=[comp.pk]),
                             {"file": SimpleUploadedFile("p.xlsx", bad)}).content.decode()
    assert "Бег в мешках" in page and "нет на листе" in page
    assert comp.events.count() == 2


def test_seed_from_season_best_and_not_better_than_pb(client, world):
    from apps.athletes.models import SeasonBest

    a, run60 = world["athlete"], world["run60"]
    SeasonBest.objects.create(athlete=a, discipline=run60.discipline, season=2027, result="7.02",
                              date=date(2027, 1, 5))
    client.force_login(world["user"])
    client.get(reverse("entries:start", args=[world["comp"].pk]))
    entry = Entry.objects.get()
    pick = client.get(reverse("entries:pick", args=[entry.pk, a.pk])).content.decode()
    assert 'hx-target="#sheet" hx-swap="innerHTML"' in pick  # чип не должен заменять саму таблицу
    client.post(reverse("entries:add_row", args=[entry.pk]), {"athlete": a.pk, "event": run60.pk})
    row = entry.rows.get()
    assert (row.seed_result, row.seed_from_sb) == ("7.02", True)  # SB текущего сезона
    client.post(reverse("entries:update_row", args=[entry.pk, row.pk]), {"seed_result": "6.80"})
    row.refresh_from_db()
    assert row.seed_result == "7.02"  # из SB не правится

    # без SB результат вводится вручную и не может быть лучше PB
    SeasonBest.objects.all().delete()
    client.post(reverse("entries:add_row", args=[entry.pk]), {"athlete": a.pk, "event": run60.pk})  # снять
    client.post(reverse("entries:add_row", args=[entry.pk]), {"athlete": a.pk, "event": run60.pk})  # добавить
    row = entry.rows.get()
    assert (row.seed_result, row.seed_from_sb) == ("", False)
    response = client.post(reverse("entries:update_row", args=[entry.pk, row.pk]), {"seed_result": "6.80"})
    assert "лучше личного рекорда (6.95)" in response.content.decode()


def test_season_from_date_and_previous_season_fallback(world):
    from apps.athletes.models import SeasonBest
    from apps.entries.services.checks import season_best

    a, run60 = world["athlete"], world["run60"]
    old = SeasonBest.objects.create(athlete=a, discipline=run60.discipline, result="7.10", date=date(2026, 2, 10))
    assert old.season == 2026
    assert season_best(a, run60) == old  # соревнование 2027 года, SB 2027 нет: берётся 2026
    new = SeasonBest.objects.create(athlete=a, discipline=run60.discipline, result="7.05", date=date(2027, 1, 3))
    assert season_best(a, run60) == new


def test_drafts_hidden_from_organizer_and_team_excel(client, admin_client, world):
    client.force_login(world["user"])
    client.get(reverse("entries:start", args=[world["comp"].pk]))
    entry = Entry.objects.get()
    client.post(reverse("entries:add_row", args=[entry.pk]), {"athlete": world["athlete"].pk,
                                                              "event": world["run60"].pk})
    entry.status, entry.submitted_at = "submitted", timezone.now()
    entry.save()
    page = admin_client.get(reverse("entries:organizer", args=[world["comp"].pk])).content.decode()
    assert "Иванов Пётр" not in page and "неотправленные строки (1)" in page
    ws = openpyxl.load_workbook(BytesIO(client.get(reverse("entries:export", args=[entry.pk])).content)).active
    assert ws.max_row == 1


def test_best_value_from_result_and_short_track(db):
    from apps.athletes.models import SeasonBest
    from apps.protocols.services.naming import event_titles
    from apps.protocols.services.start_lists import default_lanes

    a = Athlete.objects.create(last_name="А", first_name="Б", sex="M", birth_date=date(2000, 1, 1),
                               region=Region.objects.get(name="Брестская"))
    sh = Discipline.objects.get(code="run-400-sh")
    assert sh.short_track and sh.name == "400 м шорт-трек"
    sb = SeasonBest.objects.create(athlete=a, discipline=sh, season=2027, result="48.10", date=date(2027, 1, 5))
    sb.refresh_from_db()
    assert str(sb.value) == "48.100"
    comp = Competition.objects.create(name="Т", city="Минск", start_date=date(2027, 1, 14), end_date=date(2027, 1, 14),
                                      entries_deadline=timezone.now())
    group = AgeGroup.objects.create(competition=comp, category="SEN")
    ev = CompetitionEvent.objects.create(competition=comp, discipline=sh, age_group=group, sex="M")
    assert event_titles(ev) == ("Бег 400 метров шорт-трек. Мужчины", "Бег 400 шт Мужчины")
    assert default_lanes(ev) == 6
    ev.discipline = Discipline.objects.get(code="run-400")
    assert default_lanes(ev) == 8


def test_organizer_entry_buttons_set_status_and_comment(admin_client, world):
    entry = Entry.objects.create(competition=world["comp"],
                                 organization=Organization.objects.get(name="Брестская область"), status="submitted")
    EntryRow.objects.create(entry=entry, athlete=world["athlete"], event=world["run60"], seed_result="7.00",
                            status="pending")
    url = reverse("entries:organizer_entry", args=[entry.pk])
    for status, label, css in [("returned", "Возвращена на доработку", "warn"), ("rejected", "Отклонена", "err"),
                               ("accepted", "Принята", "ok")]:
        admin_client.post(url, {"status": status, "comment": "поправьте"})
        entry.refresh_from_db()
        assert (entry.status, entry.comment) == (status, "поправьте")
        page = admin_client.get(reverse("entries:organizer", args=[world["comp"].pk])).content.decode()
        assert f'class="badge {css}">{label}' in page
    assert entry.rows.get().status == "accepted"  # принятая заявка принимает и строки


def test_registry_hides_foreigners_number_and_rank(client, world):
    russia = Region.objects.create(name="Россия", kind="country")
    Athlete.objects.create(last_name="Иностранцев", first_name="Иван", sex="M", birth_date=date(2000, 1, 1),
                           region=russia, rank="МС")
    page = client.get(reverse("athletes:registry")).content.decode()
    assert "Иванов Пётр" in page and "Иностранцев" not in page
    assert "<th>№</th>" not in page and "Разряд" not in page and "Россия" not in page
    assert 'href="/coaches/"' in page  # тренеры в шапке


def test_competition_with_entries_and_start_can_be_deleted(admin_client, world):
    from apps.protocols.services.start_lists import build_start

    entry = Entry.objects.create(competition=world["comp"],
                                 organization=Organization.objects.get(name="Брестская область"), status="submitted")
    EntryRow.objects.create(entry=entry, athlete=world["athlete"], event=world["run60"], seed_result="7.00",
                            status="pending")
    build_start(world["comp"], seed=1)
    response = admin_client.post(reverse("admin:competitions_competition_delete", args=[world["comp"].pk]),
                                 {"post": "yes"})
    assert response.status_code == 302
    assert not Competition.objects.filter(pk=world["comp"].pk).exists()
    assert Athlete.objects.filter(pk=world["athlete"].pk).exists()  # спортсмены остаются


def test_numbered_pager_on_athletes_and_coaches(client, db):
    from datetime import date

    from apps.accounts.models import Region
    from apps.athletes.models import Athlete, Coach

    region = Region.objects.get(name="Брестская")
    for i in range(120):
        Athlete.objects.create(last_name=f"Фамилия{i:03d}", first_name="Иван", sex="M", birth_date=date(2000, 1, 1), region=region,
                               wa_url="https://worldathletics.org/athletes/belarus/x-1")   # без результатов карточка публично скрыта
    for i in range(120):
        Coach.objects.create(last_name=f"Тренер{i:03d}", first_name="А", middle_name="Б")
    page = client.get(reverse("athletes:registry")).content.decode()
    assert 'class="pg current"' in page and 'page=3' in page and "→" in page
    page = client.get(reverse("athletes:coaches"), {"q": "Тренер", "page": 2}).content.decode()
    assert "q=%D0%A2%D1%80%D0%B5%D0%BD%D0%B5%D1%80&page=3" in page  # поиск не теряется при переходе
    assert 'class="pg current" aria-current="page">2<' in page


def test_withdrawn_entry_can_be_edited_and_resubmitted(client, db):
    from datetime import timedelta

    from django.contrib.auth import get_user_model
    from django.utils import timezone

    from apps.accounts.models import Organization, Profile
    from apps.competitions.models import Competition
    from apps.entries.models import Entry

    org = Organization.objects.get(name="Брестская область")
    user = get_user_model().objects.create_user("rep-w", password="x-test-123")
    Profile.objects.create(user=user, organization=org)
    comp = Competition.objects.create(name="Открытый", city="Брест", season="outdoor", start_date=timezone.localdate() + timedelta(days=40),
                                      end_date=timezone.localdate() + timedelta(days=40),
                                      entries_deadline=timezone.now() + timedelta(days=10))
    entry = Entry.objects.create(competition=comp, organization=org, status=Entry.Status.WITHDRAWN,
                                 submitted_at=timezone.now())
    client.force_login(user)
    page = client.get(reverse("entries:builder", args=[entry.pk])).content.decode()
    assert "Заявка отозвана. Внесите изменения" in page and "Спортсмены организации" in page
    comp.entries_deadline = timezone.now() - timedelta(days=1)
    comp.save()
    page = client.get(reverse("entries:builder", args=[entry.pk])).content.decode()
    assert "Спортсмены организации" not in page  # после дедлайна отозванную уже не подать
