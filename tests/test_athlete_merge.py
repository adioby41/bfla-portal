"""Дубли спортсменов: смена фамилии и опечатки, объединение профилей."""

from datetime import date
from decimal import Decimal

import pytest
from django.urls import reverse

from apps.accounts.models import Region
from apps.athletes.models import Athlete, NotSameAthlete, PersonalBest, SeasonBest
from apps.athletes.services import merge
from apps.competitions.models import Discipline


def mk(last, first, dob=date(2005, 3, 1), sex="F", **kw):
    region = Region.objects.first() or Region.objects.create(name="Брестская")
    return Athlete.objects.create(last_name=last, first_name=first, sex=sex, birth_date=dob, region=region, **kw)


def test_pair_kinds(db):
    assert merge.pair_kind(mk("Иванова", "Анна"), mk("Петрова", "Анна")) == merge.SURNAME
    assert merge.pair_kind(mk("Касмина", "Арина"), mk("Касьмина", "Арина")) == merge.TYPO
    assert merge.pair_kind(mk("Сидорова", "Анастасия"), mk("Сидорова", "Анасасия")) == merge.TYPO
    assert merge.pair_kind(mk("Иванов", "Иван", sex="M"), mk("Петров", "Иван", sex="M")) is None   # мужчины фамилию не меняют
    assert merge.pair_kind(mk("Иванова", "Анна"), mk("Петрова", "Анна", dob=date(2005, 3, 2))) is None
    kid = date(date.today().year - 12, 5, 5)
    assert merge.pair_kind(mk("Сидорова", "Мария", dob=kid), mk("Козлова", "Мария", dob=kid)) is None   # дети: тёзки


def test_candidates_skip_marked_different(db):
    a, b = mk("Иванова", "Мария"), mk("Петрова", "Мария")
    assert [(p.first.pk, p.second.pk) for p in merge.candidate_pairs()] == [(a.pk, b.pk)]
    merge.mark_different(b, a)
    assert merge.candidate_pairs() == []


def test_merge_moves_everything_and_keeps_former_name(db):
    lj = Discipline.objects.get(code="long-jump")
    keep, other = mk("Петрова", "Анна", middle_name=""), mk("Иванова", "Анна", middle_name="Сергеевна",
                                                           last_name_lat="Ivanova", first_name_lat="Hanna")
    PersonalBest.objects.create(athlete=keep, discipline=lj, result="6.10", date=date(2024, 6, 1))
    PersonalBest.objects.create(athlete=other, discipline=lj, result="6.35", date=date(2022, 6, 1))
    SeasonBest.objects.create(athlete=other, discipline=lj, result="6.00", date=date(2026, 6, 1))
    merge.merge(keep, other)
    keep.refresh_from_db()
    assert not Athlete.objects.filter(pk=other.pk).exists()
    assert keep.former_names == "Иванова" and keep.middle_name == "Сергеевна" and keep.last_name_lat == "Ivanova"
    assert keep.personalbests.get().value == Decimal("6.35")          # остался лучший ЛР
    assert keep.seasonbests.count() == 1


def test_merge_can_take_other_surname_as_current(db):
    keep, other = mk("Иванова", "Ольга"), mk("Петрова", "Ольга")
    merge.merge(keep, other, current_last_name="Петрова")
    keep.refresh_from_db()
    assert keep.last_name == "Петрова" and keep.former_names == "Иванова"


def test_merge_typo_does_not_remember_misspelling(db):
    keep, other = mk("Касьмина", "Арина"), mk("Касмина", "Арина")
    merge.merge(keep, other, typo=True)
    keep.refresh_from_db()
    assert keep.former_names == "" and keep.last_name == "Касьмина"


def test_merge_refuses_two_entries_in_same_event(db):
    from django.utils import timezone

    from apps.competitions.models import AgeGroup, Competition, CompetitionEvent
    from apps.entries.services import open_start

    today = timezone.localdate()
    comp = Competition.objects.create(name="Тест", city="Минск", season="indoor", start_date=today, end_date=today,
                                      entries_deadline=timezone.now(), entries_mode="open", team_scoring=False)
    event = CompetitionEvent.objects.create(competition=comp, discipline=Discipline.objects.get(code="long-jump"),
                                            age_group=AgeGroup.objects.create(competition=comp, category="SEN"), sex="F")
    a, b = mk("Иванова", "Нина"), mk("Петрова", "Нина")
    open_start.add_participant(event, a)
    open_start.add_participant(event, b)
    with pytest.raises(merge.MergeError):
        merge.merge(a, b)
    assert Athlete.objects.filter(pk=b.pk).exists()


def test_merge_moves_starts(db):
    from django.utils import timezone

    from apps.competitions.models import AgeGroup, Competition, CompetitionEvent
    from apps.entries.services import open_start
    from apps.protocols.models import HeatEntry

    today = timezone.localdate()
    comp = Competition.objects.create(name="Тест", city="Минск", season="indoor", start_date=today, end_date=today,
                                      entries_deadline=timezone.now(), entries_mode="open", team_scoring=False)
    event = CompetitionEvent.objects.create(competition=comp, discipline=Discipline.objects.get(code="long-jump"),
                                            age_group=AgeGroup.objects.create(competition=comp, category="SEN"), sex="F")
    keep, other = mk("Петрова", "Лиза"), mk("Иванова", "Лиза")
    open_start.add_participant(event, other)
    merge.merge(keep, other)
    assert keep.entry_rows.count() == 1 and HeatEntry.objects.filter(athlete=keep).count() == 1


def test_review_tab_merge_and_different(db, admin_client):
    a, b = mk("Иванова", "Дарья"), mk("Петрова", "Дарья")
    page = admin_client.get(reverse("athletes:review") + "?tab=duplicates").content.decode()
    assert "Смена фамилии" in page and "Петрова Дарья" in page
    admin_client.post(reverse("athletes:merge_athletes"), {"first": a.pk, "second": b.pk, "keep": a.pk,
                                                           "surname": "Петрова", "action": "merge"})
    a.refresh_from_db()
    assert a.last_name == "Петрова" and a.former_names == "Иванова" and not Athlete.objects.filter(pk=b.pk).exists()
    # поиск по прежней фамилии
    assert "Петрова Дарья" in admin_client.get(reverse("athletes:registry"), {"q": "Иванова"}).content.decode()
    assert "ранее: Иванова" in admin_client.get(reverse("athletes:detail", args=[a.pk])).content.decode()
    c, d = mk("Козлова", "Вера"), mk("Орлова", "Вера")
    admin_client.post(reverse("athletes:merge_athletes"), {"first": c.pk, "second": d.pk, "action": "different"})
    assert NotSameAthlete.objects.filter(first_id=min(c.pk, d.pk), second_id=max(c.pk, d.pk)).exists()


def test_merge_requires_federation_admin(db, client, django_user_model):
    a, b = mk("Иванова", "Юлия"), mk("Петрова", "Юлия")
    client.force_login(django_user_model.objects.create_user("rep", password="x"))
    r = client.post(reverse("athletes:merge_athletes"), {"first": a.pk, "second": b.pk, "keep": a.pk, "action": "merge"})
    assert r.status_code == 403 and Athlete.objects.filter(pk=b.pk).exists()


def test_same_name_different_dates(db):
    a, b = mk("Лазарь", "Артем", dob=date(2006, 2, 22), sex="M"), mk("Лазарь", "Артём", dob=date(2006, 2, 27), sex="M")
    mk("Лазарь", "Артем", dob=date(2001, 6, 1), sex="M")                                  # тёзка: годы далеко
    swapped = mk("Павлюкова", "Алина", dob=date(2008, 1, 8)), mk("Павлюкова", "Алина", dob=date(2008, 8, 1))
    pairs = {(p.first.pk, p.second.pk) for p in merge.candidate_pairs(merge.DATE)}
    assert pairs == {(a.pk, b.pk), (swapped[0].pk, swapped[1].pk)}
    merge.merge(a, b, typo=True)
    a.refresh_from_db()
    assert a.birth_date == date(2006, 2, 22) and a.former_names == ""


def test_merge_same_school_and_team_year_in_both_profiles(db):
    """У обоих профилей одно учреждение в биографии и сборная за один год: объединение не падает."""
    from apps.athletes.models import AthleteSchool, NationalTeamEntry, SportsSchool

    keep, other = mk("Горошко", "Анастасия"), mk("Раровская", "Анастасия")
    school = SportsSchool.objects.create(name="СДЮШОР 1", region=keep.region)
    AthleteSchool.objects.create(athlete=keep, school=school, kind="current", first_year=2016, last_year=2019)
    AthleteSchool.objects.create(athlete=other, school=school, kind="current", first_year=2012, last_year=2016)
    NationalTeamEntry.objects.create(athlete=keep, year=2016, section="основной")
    NationalTeamEntry.objects.create(athlete=other, year=2016, section="резерв")
    NationalTeamEntry.objects.create(athlete=other, year=2015, section="резерв")
    merge.merge(keep, other)
    row = AthleteSchool.objects.get(athlete=keep)
    assert (row.first_year, row.last_year) == (2012, 2019)
    assert sorted(keep.national_team.values_list("year", "section")) == [(2015, "резерв"), (2016, "основной")]
