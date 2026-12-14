"""Загрузка участников без заявок (как на Карбышеве 2026): поиск в базе по дате рождения с опечаткой в ФИО,
принадлежность по команде, перенос «Из онлайна» в базу без самосовпадения и с разрядами."""

from datetime import date, datetime, timedelta
from decimal import Decimal as D

import pytest
from django.utils import timezone

from apps.accounts.models import Region
from apps.accounts.services.regions import guess_region_name
from apps.athletes.models import Athlete
from apps.athletes.services import guests
from apps.competitions.models import AgeGroup, Competition, CompetitionEvent, Discipline
from apps.entries.services import open_start
from apps.protocols.models import HeatEntry
from apps.protocols.services import results_apply


@pytest.mark.parametrize("text, region", [
    ("Брест ЦОР", "Брестская"), ("Пинск БОЦСДЮШОР_проф.", "Брестская"), ("Брестский ДЮСШ_Прибужье", "Брестская"),
    ("Давид-Городок ДЮСШ", "Брестская"), ("Жодино СДЮШОР_БЕЛАЗ", "Минская"), ("Минская обл.", "Минская"),
    ("Минск РГУОР", "г.Минск"), ("г. Минск", "г.Минск"), ("Могилев СДЮШОР_Динамо", "Могилевская"),
    ("Слоним ДЮСШ_1", "Гродненская"), ("Светлогорск ЦТДиМ «Ювента»", "Гомельская"), ("Mg", "Могилевская"),
    ("Тула СШОР_Легкая_атлетика", None), ("Московская обл", None), ("Выборг СШОР_Фаворит", None),
    ("Смоленск СШОР", None), ("Иваново ДЮСШ", None), ("", None), ("СДЮШОР-3", None),
])
def test_guess_region_name(text, region):
    assert guess_region_name(text) == region


def _athlete(last, first, born, sex="F", status=Athlete.Status.ACTIVE, region="Брестская"):
    return Athlete.objects.create(last_name=last, first_name=first, sex=sex, birth_date=born, status=status,
                                  region=Region.objects.get(name=region))


@pytest.mark.django_db
def test_typo_in_name_found_by_birth_date():
    base = _athlete("Тациенко", "Кира", date(2010, 7, 19))
    found, from_db = open_start.get_athlete("Тациеко", "Кира", "F", birth_date=date(2010, 7, 19), team="Брест УОР")
    assert found == base and from_db
    # другая дата — не он
    other, from_db = open_start.get_athlete("Тациеко", "Кира", "F", birth_date=date(2011, 7, 19), team="Брест УОР")
    assert not from_db and other.is_guest


@pytest.mark.django_db
def test_two_similar_with_same_date_is_not_guessed():
    _athlete("Соколовская", "София", date(2012, 1, 12))
    _athlete("Солколовская", "Софья", date(2012, 1, 12))
    found, from_db = open_start.get_athlete("Соколовска", "Софья", "F", birth_date=date(2012, 1, 12))
    assert not from_db


@pytest.mark.django_db
def test_guest_region_from_team():
    belarus, _ = open_start.get_athlete("Новикова", "Анна", "F", birth_date=date(2012, 3, 3), team="Пинск БОЦСДЮШОР")
    assert belarus.is_guest and belarus.region.name == "Брестская"
    russia, _ = open_start.get_athlete("Сидорова", "Анна", "F", birth_date=date(2012, 3, 3), team="Тула СШОР")
    assert russia.region.name == open_start.GUEST_REGION
    # тот же участник позже с командой: область дописывается
    unknown, _ = open_start.get_athlete("Петрова", "Анна", "F", birth_date=date(2012, 3, 3))
    again, _ = open_start.get_athlete("Петрова", "Анна", "F", birth_date=date(2012, 3, 3), team="Могилев УОР")
    assert again == unknown and again.region.name == "Могилевская"


@pytest.fixture
def comp_60(db):
    tz = timezone.get_current_timezone()
    day = date(2026, 12, 4)
    comp = Competition.objects.create(
        name="Турнир", city="Брест", season="indoor", start_date=day, end_date=day,
        entries_deadline=timezone.now() - timedelta(days=1), entries_mode="open", team_scoring=False)
    u16 = AgeGroup.objects.create(competition=comp, category="U16")
    return CompetitionEvent.objects.create(competition=comp, discipline=Discipline.objects.get(code="run-60"),
                                           age_group=u16, sex="F",
                                           start_at=datetime.combine(day, datetime.min.time(), tzinfo=tz))


@pytest.mark.django_db
def test_promote_guest_with_full_date_and_rank(comp_60):
    guest, _ = open_start.get_athlete("Юнчик", "Анна", "F", birth_date=date(2012, 11, 30), team="Тула")
    open_start.add_participant(comp_60, guest, team="Пинск", heat=1, lane=3)
    item = HeatEntry.objects.get(athlete=guest)
    item.result_value = D("8.08")
    item.save()
    results_apply._assign_ranks(comp_60, [item])
    assert item.rank == ""                            # «Без принадлежности»: как иностранец
    item.save()
    # раньше падало «В базе уже есть …»: находило саму карточку участника
    guests.promote(guest, birth_date=guest.birth_date, region=Region.objects.get(name="Брестская"))
    item.refresh_from_db()
    assert item.rank == "1"                           # 60 м: 1 разряд ≤ 8,14 у женщин


@pytest.mark.django_db
def test_link_guest_moves_and_ranks(comp_60):
    base = _athlete("Юнчиц", "Анна", date(2012, 11, 30))
    guest = Athlete.objects.create(last_name="Юнчик", first_name="Анна", sex="F", birth_date=date(2012, 11, 30),
                                   status=Athlete.Status.GUEST, region=open_start.guest_region())
    open_start.add_participant(comp_60, guest, team="Пинск", heat=1, lane=3)
    HeatEntry.objects.filter(athlete=guest).update(result_value=D("8.08"))
    guests.link(guest, base)
    item = HeatEntry.objects.get(athlete=base)
    assert item.rank == "1"
