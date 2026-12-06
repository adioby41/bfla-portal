"""Реестр судей: регистрация, связь с карточкой человека, подтверждение регКС, права, история."""

from datetime import date

import pytest
from django.contrib.auth import get_user_model

from apps.accounts.models import Region
from apps.accounts.services import grants
from apps.athletes.models import Athlete
from apps.judging.models import Judge, JudgeCategory, Level, Kind, PastCompetition, Position
from apps.judging.services import access, registry

D = date(1980, 2, 3)


def regions():
    return Region.objects.get(name="Брестская"), Region.objects.get(name="Гомельская")


def reg(**kw):
    brest, _ = regions()
    data = dict(email="ivanov@example.org", password="Pass-12345", last="Иванов", first="Пётр", middle="Сергеевич",
                birth=D, sex="M", region=brest)
    data.update(kw)
    return registry.register(**data)


def user(name):
    return get_user_model().objects.create_user(name, password="x")


def test_register_links_to_athlete_card(db):
    brest, _ = regions()
    a = Athlete.objects.create(last_name="Иванов", first_name="Пётр", middle_name="Сергеевич", sex="M",
                               birth_date=D, region=brest)
    j = reg(category=JudgeCategory.objects.get(code="first"), category_date=date(2019, 4, 2), document="123")
    a.refresh_from_db()
    assert j.person_id == a.person_id and j.person.user.username == "ivanov@example.org"
    assert j.status == Judge.Status.CANDIDATE and j.current_award() is None   # категория ещё не сверена
    assert grants.active_roles(j.person.user) == {"candidate"}


def test_register_twice_or_taken_email(db):
    reg()
    with pytest.raises(registry.RegistrationError):
        reg(last="Петров")


def test_card_with_other_account_is_not_hijacked(db):
    brest, _ = regions()
    first = reg()
    u = user("other")
    j = registry.register(user=u, email="o@example.org", last="Иванов", first="Пётр", middle="Сергеевич", birth=D,
                          sex="M", region=brest)
    assert j.person_id != first.person_id


def test_confirm_and_reject_by_region_chair(db):
    brest, gomel = regions()
    j = reg(category=JudgeCategory.objects.get(code="sport"), category_date=date(2024, 1, 10))
    chair_b, chair_g, rks = user("cb"), user("cg"), user("rks")
    grants.grant(chair_b, "reg_chair", region=brest)
    grants.grant(chair_g, "reg_chair", region=gomel)
    grants.grant(rks, "rks_chair")
    assert access.can_review(chair_b, j) and not access.can_review(chair_g, j) and access.can_review(rks, j)
    assert access.can_see_private(j.person.user, j) and not access.can_see_private(chair_g, j)
    assert list(access.reviewable(chair_g, Judge.objects.all())) == []
    registry.confirm(j, chair_b)
    j.refresh_from_db()
    assert j.status == Judge.Status.ACTIVE and j.current_award().category.code == "sport"
    assert grants.active_roles(j.person.user) == {"judge"}
    registry.reject(j, chair_b, "не судил")
    assert grants.active_roles(j.person.user) == set()


def test_check_past_fixes_level(db):
    j = reg()
    item = PastCompetition.objects.create(judge=j, name="Чемпионат области", date_from=date(2024, 5, 1),
                                          date_to=date(2024, 5, 2), place="Брест", level=Level.REGION,
                                          kind=Kind.CHAMPIONSHIP, position=Position.objects.get(name="Главный судья"))
    registry.check_past(item, user("cb"), ok=True, level=Level.REPUBLIC, official=False)
    item.refresh_from_db()
    assert item.status == "confirmed" and item.level == "republic" and not item.official
