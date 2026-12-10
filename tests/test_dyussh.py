"""Спартакиада ДЮСШ: команды-школы, приглашения, «к» только у команд, зачёт 12 лучших с эстафетами, городские и
районные. Эталон очков — итоговый протокол спартакиады 09-10 г.р., Гомель, стадион «Луч», 19-20.05.2026."""

from datetime import date, timedelta
from decimal import Decimal

import pytest
from django.contrib.auth import get_user_model
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import Organization, Profile, Region
from apps.athletes.models import Athlete, AthleteDocument, SportsSchool
from apps.competitions.models import AgeGroup, Competition, CompetitionEvent, CompetitionTeam, Discipline
from apps.competitions.services import school_teams as svc
from apps.entries.models import Entry, EntryRow
from apps.entries.services import checks
from apps.entries.services import validation as v
from apps.jobs.models import OutboxEmail
from apps.scoring.services.team import Result, Scoring, score, split_groups
from tests.test_start_lists import comp  # noqa: F401


# --- зачёт: чистые функции ----------------------------------------------------------------

def _results(team: str, points: list[int], relays: set[int] = frozenset()) -> list[Result]:
    """Результаты команды так, чтобы по таблице 8-1 вышли нужные очки: место = 9 − очки."""
    return [Result(athlete_id=n, event_id=n, place=9 - p, relay=n in relays, teams=[(team, Decimal(1))])
            for n, p in enumerate(points)]


# Очки команд по видам из протокола Гомеля (стадион, 19-20.05.2026) и итог на титуле: 12 лучших вместе с эстафетами
GOMEL = {
    "1_ЦОР_Брест": ([8, 8, 8, 8, 8, 8, 7, 7, 7, 6, 5, 5, 4, 3], set(), 85),
    "5_СДЮШОР «им. Машерова»": ([8, 8, 8, 8, 7, 7, 7, 7, 7, 6, 5, 5, 4, 2], {0}, 83),     # 8 — эстафета 4×400
    "2_БОЦСДЮШОР": ([8, 8, 8, 7, 7, 7, 7, 7, 6, 6, 5, 5, 4, 1], set(), 81),
    "12_СДЮШОР_Хойники": ([8, 7, 6, 6, 6, 5, 4, 4, 4, 4, 4, 4, 3, 2], {6}, 62),          # 4 — эстафета 4×400
}


def test_best_12_with_relays_matches_gomel_protocol():
    scoring = Scoring(system="custom", custom_points=[8, 7, 6, 5, 4, 3, 2, 1], best_n=12, relays_in_best=True)
    results = []
    for team, (points, relays, _) in GOMEL.items():
        results += _results(team, points, relays)
    totals = {t.team: t.total for t in score(results, scoring)}
    assert totals == {team: expected for team, (_, _, expected) in GOMEL.items()}


def test_relays_outside_best_n_when_setting_off():
    results = _results("A", [8, 8, 8], relays={0})
    old = score(results, Scoring(best_n=1, relays=0))
    assert old[0].total == 8                       # одна лучшая, эстафета сверх N не идёт (relays=0)
    new = score(results, Scoring(best_n=1, relays_in_best=True))
    assert new[0].total == 8 and len(new[0].counted) == 1


def test_city_and_district_ranked_separately():
    scoring = Scoring(system="custom", custom_points=[8, 7, 6, 5, 4, 3, 2, 1])
    results = _results("город1", [8, 1]) + _results("район1", [7, 7]) + _results("город2", [6])
    totals = score(results, scoring)
    groups = split_groups(totals, {"город1": "city", "город2": "city", "район1": "district"},
                          [("city", "Городские"), ("district", "Районные")], scoring)
    assert [(t.team, t.rank) for t in groups[0][1]] == [("город1", 1), ("город2", 2)]
    assert [(t.team, t.rank) for t in groups[1][1]] == [("район1", 1)]


# --- список команд, приглашения, заявка ---------------------------------------------------------

@pytest.fixture
def spart(db):
    comp = Competition.objects.create(
        name="Спартакиада ДЮСШ", city="Гомель", start_date=date(2027, 5, 19), end_date=date(2027, 5, 20),
        entries_deadline=timezone.now() + timedelta(days=10), school_teams=True, affiliation_mode="school",
        scoring_system="custom", scoring_custom="8,7,6,5,4,3,2,1", scoring_best_n=12, scoring_relays_in_best=True)
    u18 = AgeGroup.objects.create(competition=comp, category="U18", birth_year_from=2010, birth_year_to=2011)
    run100 = CompetitionEvent.objects.create(competition=comp, discipline=Discipline.objects.get(code="run-100"),
                                             age_group=u18, sex="M")
    gomel_region = Region.objects.get(name="Гомельская")
    brest_region = Region.objects.get(name="Брестская")
    User = get_user_model()
    rep = User.objects.create_user("gomel-rep", password="test-pass-123")
    Profile.objects.create(user=rep, organization=Organization.objects.get(name="Гомельская область"))
    brest_rep = User.objects.create_user("brest-rep", password="test-pass-123")
    Profile.objects.create(user=brest_rep, organization=Organization.objects.get(name="Брестская область"))
    gocor = SportsSchool.objects.create(name="ГОЦОР Гомель", region=gomel_region)
    zhlobin = SportsSchool.objects.create(name="ДЮСШ Жлобин", region=gomel_region)
    kobrin = SportsSchool.objects.create(name="ДЮСШ Кобрин", region=brest_region)
    uor = SportsSchool.objects.create(name="УОР Гомель", region=gomel_region)
    athletes = []
    for i in range(4):
        a = Athlete.objects.create(last_name=f"Бегун{i}", first_name="Иван", sex="M", birth_date=date(2010, 3, 1 + i),
                                   region=gomel_region, school=uor, coaches_text="Тренеров И.И.")
        for kind in ("license", "nada"):
            AthleteDocument.objects.create(athlete=a, kind=kind, valid_until=date(2027, 12, 31))
        athletes.append(a)
    return {"comp": comp, "run100": run100, "rep": rep, "brest_rep": brest_rep, "gocor": gocor, "zhlobin": zhlobin,
            "kobrin": kobrin, "uor": uor, "athletes": athletes}


def test_region_rep_adds_school_and_invites_by_email(client, spart):
    comp = spart["comp"]
    client.force_login(spart["rep"])
    url = reverse("competitions:teams", args=[comp.pk])
    client.post(url, {"action": "add", "school": spart["zhlobin"].pk, "category": "district",
                      "email": "Zhlobin@Example.by", "full_name": "ГУ «ДЮСШ г.Жлобина»"})
    client.post(url, {"action": "add", "school": spart["gocor"].pk, "category": "city", "email": "gocor@example.by"})
    teams = list(comp.school_team_list.order_by("number"))
    # номера: в области сначала городские, потом районные
    assert [(t.number, t.school.name) for t in teams] == [(1, "ГОЦОР Гомель"), (2, "ДЮСШ Жлобин")]
    assert teams[1].label == "2_ДЮСШ Жлобин" and teams[1].email == "zhlobin@example.by"
    spart["zhlobin"].refresh_from_db()
    assert spart["zhlobin"].full_name == "ГУ «ДЮСШ г.Жлобина»"
    org = spart["zhlobin"].organization
    assert org.kind == Organization.Kind.SCHOOL and org.region.name == "Гомельская"
    user = get_user_model().objects.get(email="zhlobin@example.by")
    assert user.profile.organization == org and not user.has_usable_password()
    mail = OutboxEmail.objects.get(to=["zhlobin@example.by"])
    assert "/password/reset/" in mail.body and "Заявить" in mail.body
    page = client.get(url).content.decode()
    assert "ДЮСШ Жлобин" in page and "приглашение" in page


def test_rep_of_other_region_cannot_add_or_edit(client, spart):
    comp = spart["comp"]
    team = CompetitionTeam.objects.create(competition=comp, school=spart["gocor"], number=1)
    client.force_login(spart["brest_rep"])
    url = reverse("competitions:teams", args=[comp.pk])
    assert client.post(url, {"action": "add", "school": spart["gocor"].pk}).status_code == 403
    assert client.post(url, {"action": "delete", "team": team.pk}).status_code == 403
    client.post(url, {"action": "add", "school": spart["kobrin"].pk, "category": "district"})
    assert comp.school_team_list.filter(school=spart["kobrin"]).exists()


def test_school_entry_rows_get_school_and_team_label(spart):
    comp = spart["comp"]
    CompetitionTeam.objects.create(competition=comp, school=spart["gocor"], number=9)
    org = svc.school_organization(spart["gocor"])
    entry = Entry.objects.create(competition=comp, organization=org)
    a = spart["athletes"][0]                         # в карточке УОР, выступает за ГОЦОР
    assert checks.organization_athletes(org).filter(pk=a.pk).exists()
    row = EntryRow.objects.create(entry=entry, athlete=a, event=spart["run100"], participation="k")
    assert row.school == spart["gocor"]
    comp = Competition.objects.get(pk=comp.pk)
    assert row.affiliation(comp) == "9_ГОЦОР Гомель"
    assert row.region_text(comp) == "Гомельская"
    assert checks.entry_can_team(entry)


def test_team_only_for_schools_from_list(spart):
    comp = spart["comp"]
    CompetitionTeam.objects.create(competition=comp, school=spart["gocor"], number=1)
    svc.school_organization(spart["gocor"])
    region_entry = Entry.objects.create(competition=comp, organization=Organization.objects.get(name="Гомельская область"))
    assert not checks.entry_can_team(region_entry)
    row = EntryRow.objects.create(entry=region_entry, athlete=spart["athletes"][1], event=spart["run100"],
                                  participation="k")
    rules = checks.rules_for(comp)
    info = checks.athlete_info(row.athlete)
    row_info = v.RowInfo(id=row.pk, athlete_id=row.athlete_id, event_id=row.event_id, participation="k",
                         organization_id=region_entry.organization_id)
    found = v.validate_row(row_info, info, checks.event_info(spart["run100"]), rules, timezone.now(), [])
    assert "not_team_school" in {i.code for i in found}
    # личный старт за УОР из карточки
    assert row.affiliation(Competition.objects.get(pk=comp.pk)) == "УОР Гомель"


@pytest.mark.django_db
def test_dyussh_disciplines_and_relay_of_three():
    for code in ("steeple-1500", "steeple-1500-sh", "steeple-2000-sh", "relay-600-400-200-sh"):
        assert Discipline.objects.filter(code=code).exists(), code
    relay = Discipline.objects.get(code="relay-600-400-200-sh")
    assert relay.is_relay and relay.relay_size == 3
    assert Discipline.objects.get(code="relay-4x100").relay_size == 4


def test_collection_with_school_teams(db, admin_client, comp):
    """Сборник спартакиады: колонка «Область», две таблицы зачёта и нумерация команд со школами в личном."""
    from io import BytesIO

    from pypdf import PdfReader

    from apps.athletes.models import SportsSchool
    from tests.test_results_protocol_v2 import _results

    region = Region.objects.get(name="Гомельская")
    city = SportsSchool.objects.create(name="ГОЦОР Гомель", region=region, full_name="У «Гомельский ОЦОР»")
    district = SportsSchool.objects.create(name="ДЮСШ Жлобин", region=region)
    personal = SportsSchool.objects.create(name="УОР Гомель", region=region)
    athletes = list(Athlete.objects.filter(entry_rows__entry__competition=comp).distinct())
    for n, a in enumerate(athletes):
        a.school = [city, district, personal][n % 3]
        a.save()
    CompetitionTeam.objects.create(competition=comp, school=city, number=1, category="city")
    CompetitionTeam.objects.create(competition=comp, school=district, number=2, category="district")
    comp.school_teams, comp.affiliation_mode = True, "school"
    comp.save()
    _results(admin_client, comp)
    response = admin_client.get(reverse("protocols:competition_results_pdf", args=[comp.pk]))
    text = "".join(p.extract_text() for p in PdfReader(BytesIO(response.content)).pages).lower().replace(" ", "")
    for part in ("нумерациякоманд", "1_гоцоргомель", "гомельскийоцор", "школывличномпервенстве", "уоргомель",
                 "область"):
        assert part in text, part
