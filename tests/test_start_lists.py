"""Формирование старта по заявкам, выгрузка в Lynx, экраны секретаря."""

import codecs

from datetime import date, datetime, timedelta
from decimal import Decimal

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.lynx.services.evt import FIELD_CODE
from apps.accounts.models import Organization, Region
from apps.athletes.models import Athlete
from apps.competitions.models import AgeGroup, Competition, CompetitionEvent, Discipline
from apps.entries.models import Entry, EntryRow
from apps.protocols.models import Heat, HeatEntry
from apps.protocols.services.naming import event_titles
from apps.protocols.services.start_lists import build_start, competition_evt


@pytest.fixture
def comp(db):
    tz = timezone.get_current_timezone()
    competition = Competition.objects.create(
        name="Тест", city="Минск", season="indoor", start_date=date(2027, 1, 14), end_date=date(2027, 1, 16),
        entries_deadline=timezone.now() + timedelta(days=1),
    )
    sen = AgeGroup.objects.create(competition=competition, category="SEN", birth_year_to=2007)
    run60 = CompetitionEvent.objects.create(competition=competition, discipline=Discipline.objects.get(code="run-60"),
                                            age_group=sen, sex="M", start_at=datetime(2027, 1, 14, 10, 0, tzinfo=tz))
    lj = CompetitionEvent.objects.create(competition=competition, discipline=Discipline.objects.get(code="long-jump"),
                                         age_group=sen, sex="M", start_at=datetime(2027, 1, 14, 11, 0, tzinfo=tz))
    regions = {r.name: r for r in Region.objects.all()}
    entries = {}
    for i in range(11):
        region = "Брестская" if i % 2 else "Витебская"
        org = Organization.objects.get(name=f"{region} область")
        entry = entries.get(region) or Entry.objects.create(competition=competition, organization=org,
                                                            status=Entry.Status.SUBMITTED)
        entries[region] = entry
        athlete = Athlete.objects.create(last_name=f"Спринтер{i:02d}", first_name="Иван", sex="M",
                                         birth_date=date(2000, 1, 1 + i), region=regions[region])
        EntryRow.objects.create(status="pending", entry=entry, athlete=athlete, event=run60, seed_result=f"{6.8 + i / 100:.2f}",
                                seed_value=Decimal(f"{6.8 + i / 100:.2f}"))
        if i < 5:
            EntryRow.objects.create(status="pending", entry=entry, athlete=athlete, event=lj, seed_result="7.00", seed_value=Decimal("7"))
    # черновик в старт не идёт
    draft = Entry.objects.create(competition=competition, organization=Organization.objects.get(name="г.Минск"))
    lone = Athlete.objects.create(last_name="Черновой", first_name="Пётр", sex="M", birth_date=date(1999, 1, 1),
                                  region=regions["г.Минск"])
    EntryRow.objects.create(status="pending", entry=draft, athlete=lone, event=run60)
    return competition


def test_build_start(comp):
    assert build_start(comp, seed=1) == 3  # 60 м: 11 человек на 8 дорожках = 2 забега; длина: 1 поток
    run60 = comp.events.get(discipline__code="run-60")
    heats = list(run60.heats.all())
    assert [h.round for h in heats] == [1, 1]
    assert sorted(h.entries.count() for h in heats) == [5, 6]
    assert heats[1].start_at - heats[0].start_at == timedelta(minutes=5)
    assert not HeatEntry.objects.filter(athlete__last_name="Черновой").exists()

    lj = comp.events.get(discipline__code="long-jump")
    assert lj.heats.get().round == 3
    assert sorted(lj.heats.get().entries.values_list("position", flat=True)) == [1, 2, 3, 4, 5]

    # номера: по алфавиту внутри области (Брестская раньше Витебской), один на все виды
    rows = EntryRow.objects.filter(entry__competition=comp).exclude(entry__status="draft")
    bib = {r.athlete.last_name: r.bib for r in rows}
    assert bib["Спринтер01"] == 1 and bib["Спринтер00"] == 6
    assert len({(r.athlete_id, r.bib) for r in rows}) == 11
    assert [e.lynx_number for e in comp.events.order_by("start_at")] == [1, 2]


def test_rebuild_keeps_bibs(comp):
    build_start(comp, seed=1)
    first = dict(EntryRow.objects.filter(entry__competition=comp).values_list("id", "bib"))
    build_start(comp, seed=2)
    assert dict(EntryRow.objects.filter(entry__competition=comp).values_list("id", "bib")) == first
    assert Heat.objects.filter(event__competition=comp).count() == 3


def test_competition_evt(comp):
    build_start(comp, seed=1)
    lines = competition_evt(comp).split("\n")
    assert lines[0].startswith(f"1,1,1,Бег 60 Мужчины,14.01.2027 10.00,,,,,{comp.pk},1-1-1,")
    field_header = next(line for line in lines if ",LJ1," in line)
    assert field_header.startswith("2,3,1,Прыжок в длину Мужчины,LJ1,1,14.01.2027 11.00")
    old = next(line for line in competition_evt(comp, etiming=True).split("\n") if "#L" in line)
    assert old.startswith(f"2,3,1,#L{comp.pk} Прыжок в длину Мужчины,LJ1,1,14.01.2027 11.00")
    athlete = lines[1].split(",")
    assert len(athlete) == 18 and athlete[12].endswith(".2000")


def test_titles():
    class G:
        category = "U20"

    class D:
        group, name, distance_m = "run", "10000 м", 10000

    class E:
        discipline, age_group, sex = D, G, "F"

    assert event_titles(E) == ("Бег 10 000 метров. Юниорки U20", "Бег 10000 Юниорки U20")


def test_secretary_pages(admin_client, comp):
    response = admin_client.post(reverse("protocols:build", args=[comp.pk]))
    assert response.status_code == 302
    page = admin_client.get(reverse("protocols:start", args=[comp.pk])).content.decode()
    assert "Бег 60 метров. Мужчины" in page
    run60 = comp.events.get(discipline__code="run-60")
    assert admin_client.get(reverse("protocols:event", args=[run60.pk])).status_code == 200
    evt = admin_client.get(reverse("protocols:lynx_evt", args=[comp.pk]))
    assert evt.content[:2] == codecs.BOM_UTF16_LE and evt.content.decode("utf-16").startswith("1,1,1,")   # как в файле, который заработал в Lynx
    text = evt.content.decode("utf-16")
    url = reverse("protocols:lynx_evt", args=[comp.pk])
    assert admin_client.get(url + "?enc=utf8").content.decode("utf-8") == text
    assert admin_client.get(url + "?enc=bom").content.decode("utf-8-sig") == text
    assert admin_client.get(url + "?enc=cp1251").content.decode("cp1251") == text
    assert "\r\n" in text and "\r\n" not in admin_client.get(url + "?eol=lf").content.decode("utf-16")  # CRLF как у производителя
    track = admin_client.get(url + "?kind=track")
    field = admin_client.get(url + "?kind=field")
    t_lines = [l for l in track.content.decode("utf-16").splitlines() if not l.startswith(",")]
    f_lines = [l for l in field.content.decode("utf-16").splitlines() if not l.startswith(",")]
    assert t_lines and f_lines and not any(FIELD_CODE.match(l.split(",")[4]) for l in t_lines)  # в беговом нет технических
    assert all(FIELD_CODE.match(l.split(",")[4]) for l in f_lines)                              # в техническом только они
    assert len(t_lines) + len(f_lines) == len([l for l in text.splitlines() if not l.startswith(",")])
    assert "lynx-track.evt" in track["Content-Disposition"] and "lynx-field.evt" in field["Content-Disposition"]
    # VeriLynx: те же технические виды, но строкой FinishLynx (без «#L»), с теми же номерами вида, круга и потока
    veri = admin_client.get(url + "?kind=verilynx")
    v_text = veri.content.decode("utf-16")
    v_lines = [l for l in v_text.splitlines() if not l.startswith(",")]
    assert "lynx-verilynx.evt" in veri["Content-Disposition"]
    assert [l.split(",")[:3] for l in v_lines] == [l.split(",")[:3] for l in f_lines]
    assert not any(FIELD_CODE.match(l.split(",")[4]) for l in v_lines)
    assert all(l.split(",")[10] == "-".join(l.split(",")[:3]) for l in v_lines)
    f_people = [l for l in field.content.decode("utf-16").splitlines() if l.startswith(",")]
    assert [l for l in v_text.splitlines() if l.startswith(",")] == f_people          # спортсмены и порядок те же
    short = admin_client.get(url + "?format=minimal").content.decode("utf-16").splitlines()
    assert short[0].count(",") == 3 and short[1].startswith(",")                    # «вид, раунд, забег, название»

    # перенос в другой забег
    item = HeatEntry.objects.filter(heat__event=run60, heat__number=2).first()
    admin_client.post(reverse("protocols:move", args=[run60.pk]), {f"heat-{item.pk}": "1", f"pos-{item.pk}": "9"})
    item.refresh_from_db()
    assert (item.heat.number, item.position) == (1, 9)

    pdf = admin_client.get(reverse("protocols:event_pdf", args=[run60.pk]))
    assert pdf.status_code == 200
    if pdf["Content-Type"] == "application/pdf":
        assert pdf.content[:4] == b"%PDF"
    else:  # без WeasyPrint отдаётся страница для печати
        assert "Забег 1" in pdf.content.decode()


def test_secretary_pages_closed_for_representative(client, comp):
    from django.contrib.auth import get_user_model

    from apps.accounts.models import Profile

    user = get_user_model().objects.create_user("rep", password="x-test-123")
    Profile.objects.create(user=user, organization=Organization.objects.get(name="Брестская область"))
    client.force_login(user)
    assert client.get(reverse("protocols:start", args=[comp.pk])).status_code == 403
    assert client.get(reverse("protocols:lynx_evt", args=[comp.pk])).status_code == 403


def test_athlete_entered_twice_starts_once(comp):
    run60 = comp.events.get(discipline__code="run-60")
    athlete = Athlete.objects.get(last_name="Спринтер00")
    other = Entry.objects.create(competition=comp, organization=Organization.objects.get(name="Гомельская область"),
                                 status=Entry.Status.SUBMITTED)
    EntryRow.objects.create(status="pending", entry=other, athlete=athlete, event=run60)
    build_start(comp, seed=3)
    assert HeatEntry.objects.filter(heat__event=run60, athlete=athlete).count() == 1


def test_affiliation_single_column_region_or_school(comp):
    from apps.athletes.models import SportsSchool

    build_start(comp, seed=1)
    athlete = Athlete.objects.get(last_name="Спринтер01")
    assert f",Спринтер01,Иван,Брестская," in competition_evt(comp)
    school = SportsSchool.objects.create(name="СДЮШОР №1", region=athlete.region)
    athlete.school = school
    athlete.save()
    comp.affiliation_mode = "school"
    comp.save()
    assert f",Спринтер01,Иван,СДЮШОР №1," in competition_evt(comp)
    # у кого школы нет, остаётся область
    assert f",Спринтер00,Иван,Витебская," in competition_evt(comp)


def test_event_affiliation_from_entries_of_both_regions(comp, admin_client):
    """Спортсмена с двумя областями в виде заявили обе: одна лично, другая в команду. В протоколе обе области,
    очки только той, что заявила в команду (вторая всегда ×0,5). Заявила одна — в протоколе всё равно обе,
    не заявившая — «л» (Дима, 10.12.2026)."""
    from decimal import Decimal as D

    from apps.scoring.services.standings import row_teams

    brest, grodno = Region.objects.get(name="Брестская"), Region.objects.get(name="Гродненская")
    a = Athlete.objects.create(last_name="Двойной", first_name="Иван", sex="M", birth_date=date(2000, 5, 5),
                               region=brest, region2=grodno)
    run60, lj = comp.events.get(discipline__code="run-60"), comp.events.get(discipline__code="long-jump")
    e_brest = Entry.objects.get(competition=comp, organization__name="Брестская область")
    e_grodno = Entry.objects.create(competition=comp, organization=Organization.objects.get(name="Гродненская область"),
                                    status=Entry.Status.SUBMITTED)
    EntryRow.objects.create(status="pending", entry=e_brest, athlete=a, event=run60, participation="l")
    EntryRow.objects.create(status="pending", entry=e_grodno, athlete=a, event=run60, participation="k")
    EntryRow.objects.create(status="pending", entry=e_grodno, athlete=a, event=lj, participation="k")
    build_start(comp, seed=1)

    item = HeatEntry.objects.get(heat__event=run60, athlete=a)
    row = item.entry_row
    assert row.entry == e_brest and row.affiliation(comp) == "Брестская-Гродненская"
    assert row.part_label == "л/к" and row.scoring_part() == "k"
    assert row_teams(row, comp) == [("Гродненская", D("0.5"))]
    lj_row = HeatEntry.objects.get(heat__event=lj, athlete=a).entry_row
    assert lj_row.affiliation(comp) == "Брестская-Гродненская" and lj_row.part_label == "л/к"
    assert row_teams(lj_row, comp) == [("Гродненская", D("0.5"))]

    # секретарь правит принадлежность в виде и участие на странице старта
    page = admin_client.get(reverse("protocols:event", args=[run60.pk])).content.decode()
    assert f'name="aff-{item.pk}"' in page
    data = {f"aff-{item.pk}": "Гродненская", f"part-{item.pk}": "к"}
    admin_client.post(reverse("protocols:move", args=[run60.pk]), data)
    row.refresh_from_db()
    assert row.region_manual and row.affiliation(comp) == "Гродненская" and row_teams(row, comp) == [("Гродненская", D(1))]
    build_start(comp, seed=2)                       # ручная правка не сбрасывается при пересборке
    row.refresh_from_db()
    assert row.affiliation(comp) == "Гродненская"
    admin_client.post(reverse("protocols:move", args=[run60.pk]), {f"aff-{item.pk}": "Брестская-Пинская", f"part-{item.pk}": "к"})
    row.refresh_from_db()
    assert row.affiliation(comp) == "Гродненская"   # ошибка: такой области нет, ничего не поменялось


def test_verilynx_only_horizontal_jumps(comp):
    """В файл для VeriLynx идут только прыжки с заступом (длина, тройной, пятерной), без метаний и высоты."""
    sen = comp.age_groups.first()
    for code in ("shot-put", "high-jump", "triple-jump"):
        CompetitionEvent.objects.create(competition=comp, discipline=Discipline.objects.get(code=code), age_group=sen, sex="M")
    names = [l.split(",")[3] for l in competition_evt(comp, kind="verilynx").splitlines() if l and not l.startswith(",")]
    assert any("длину" in n for n in names) and any("Тройной" in n for n in names)
    assert not any("ядра" in n or "высоту" in n for n in names)
    field = [l for l in competition_evt(comp, kind="field").splitlines() if l and not l.startswith(",")]
    assert len(field) > len(names)                       # для FieldLynx технические виды все
