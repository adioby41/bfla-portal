"""Карточка человека: один человек может быть спортсменом, тренером, а дальше и судьёй."""

from datetime import date

import pytest
from django.core.management import call_command

from apps.accounts.models import Region
from apps.athletes.models import Athlete, Coach
from apps.athletes.services import merge
from apps.athletes.services.coach_tools import merge_coaches
from apps.people.models import Person, PersonLog, PersonMatch
from apps.people.services import linking
from apps.people.services.matching import DATE, INITIALS, NO_DATE, NO_MIDDLE, SAME, TYPO, Who, compare

D = date(1985, 4, 12)


def W(last, first, middle="", birth=D):
    return Who(last, first, middle, birth)


@pytest.mark.parametrize("a,b,expected", [
    (W("Иванов", "Пётр", "Сергеевич"), W("ИВАНОВ", "Петр", "сергеевич"), SAME),
    (W("Иванов", "Пётр", "Сергеевич"), W("Иванов", "Пётр", ""), NO_MIDDLE),
    (W("Касмин", "Пётр", "Сергеевич"), W("Касьмин", "Пётр", "Сергеевич"), TYPO),
    (W("Иванов", "Пётр", "Сергеевич"), W("Иванов", "Пётр", "Сергеевич", None), NO_DATE),
    (W("Иванов", "Пётр", "Сергеевич"), W("Иванов", "Пётр", "Сергеевич", date(1985, 12, 4)), DATE),
    (W("Иванов", "Пётр", "Сергеевич"), W("Иванов", "Пётр", "Сергеевич", date(1986, 4, 12)), DATE),
    (W("Иванов", "П", "С", None), W("Иванов", "Пётр", "Сергеевич"), INITIALS),
    (W("Иванов", "Пётр", "Сергеевич"), W("Иванов", "Павел", "Сергеевич"), None),
    (W("Иванов", "Пётр", "Сергеевич"), W("Петров", "Пётр", "Сергеевич"), None),
    (W("Иванов", "Пётр", "Сергеевич"), W("Иванов", "Пётр", "Сергеевич", date(1990, 1, 1)), None),
    (W("Иванов", "П", "С", None), W("Иванов", "П", "С", None), NO_DATE),  # без даты точного совпадения нет
])
def test_compare(a, b, expected):
    assert compare(a, b) == expected
    assert compare(b, a) == expected


def region():
    return Region.objects.first() or Region.objects.create(name="Брестская")


def athlete(last="Иванов", first="Пётр", middle="Сергеевич", dob=D, **kw):
    return Athlete.objects.create(last_name=last, first_name=first, middle_name=middle, sex="M", birth_date=dob,
                                  region=region(), **kw)


def coach(last="Иванов", first="Пётр", middle="Сергеевич", dob=D):
    return Coach.objects.create(last_name=last, first_name=first, middle_name=middle, birth_date=dob)


def test_exact_match_links_athlete_and_coach(db):
    a = athlete()
    c = coach(last="Иванов", first="Петр", middle="сергеевич")
    a.refresh_from_db(), c.refresh_from_db()
    assert a.person_id and a.person_id == c.person_id
    assert Person.objects.count() == 1
    assert a.person.sex == "M"
    assert PersonLog.objects.filter(person=a.person, action="linked", auto=True).count() == 2


def test_similar_goes_to_queue_not_linked(db):
    a = athlete()
    c = coach(middle="", dob=None)
    a.refresh_from_db(), c.refresh_from_db()
    assert a.person_id != c.person_id
    m = PersonMatch.objects.get()
    assert m.status == "open" and m.reason == NO_DATE
    linking.decide(m, same=True)
    c.refresh_from_db()
    assert c.person_id == a.person_id
    m.refresh_from_db()
    assert m.status == "same"


def test_merge_is_reversible(db):
    a = athlete()
    c = coach(first="П", middle="С", dob=None)
    keep, other = Athlete.objects.get(pk=a.pk).person, Coach.objects.get(pk=c.pk).person
    linking.merge_persons(keep, other)
    assert keep.coaches.get() == c
    other.refresh_from_db()
    assert other.merged_into == keep
    linking.unmerge(other)
    c.refresh_from_db(), other.refresh_from_db()
    assert c.person_id == other.pk and other.merged_into is None
    assert PersonMatch.objects.get().status == "different"


def test_unlink_moves_role_to_new_card(db):
    a, c = athlete(), coach()
    c.refresh_from_db()
    old = c.person
    new = linking.unlink(c)
    c.refresh_from_db()
    assert c.person == new and new != old
    assert old.athletes.get() == a
    assert PersonMatch.objects.get().status == "different"


def test_deleting_last_role_drops_card(db):
    c = coach(last="Сидоров")
    pid = Coach.objects.get(pk=c.pk).person_id
    c.delete()
    assert not Person.objects.filter(pk=pid).exists()


def test_athlete_duplicate_merge_keeps_coach_link(db):
    keep = athlete(middle="")
    other = athlete(middle="Сергеевич")
    c = coach()  # точно совпадает с other
    other.refresh_from_db(), c.refresh_from_db(), keep.refresh_from_db()
    assert other.person_id == c.person_id != keep.person_id
    merge.merge(keep, other, typo=True)
    c.refresh_from_db()
    assert c.person_id == keep.person_id


def test_coach_duplicate_merge_absorbs_card(db):
    a, b = coach(first="П", middle="С", dob=None), coach(first="П", middle="С", dob=None)
    merge_coaches(a, [b])
    a.refresh_from_db()
    assert Person.objects.filter(merged_into__isnull=True, coaches=a).count() == 1


def test_queue_command_is_idempotent(db, capsys):
    athlete(), coach(middle="", dob=None)
    call_command("people_queue")
    call_command("people_queue")
    assert PersonMatch.objects.count() == 1


@pytest.mark.django_db(transaction=True)
def test_data_migration_links_existing():
    from django.db import connection
    from django.db.migrations.executor import MigrationExecutor

    before = [("people", "0001_initial"), ("athletes", "0024_athlete_person_coach_person")]
    ex = MigrationExecutor(connection)
    ex.migrate(before)
    apps = ex.loader.project_state(before).apps
    R = apps.get_model("accounts", "Region")
    A, C = apps.get_model("athletes", "Athlete"), apps.get_model("athletes", "Coach")
    reg = R.objects.first() or R.objects.create(name="Брестская")
    a = A.objects.create(last_name="Иванов", first_name="Пётр", middle_name="Сергеевич", sex="M", birth_date=D,
                         region=reg)
    c1 = C.objects.create(last_name="ИВАНОВ", first_name="Петр", middle_name="Сергеевич", birth_date=D)
    c2 = C.objects.create(last_name="Иванов", first_name="П", middle_name="С")
    ex = MigrationExecutor(connection)
    ex.loader.build_graph()
    ex.migrate([("people", "0002_link_existing")])
    a, c1, c2 = Athlete.objects.get(pk=a.pk), Coach.objects.get(pk=c1.pk), Coach.objects.get(pk=c2.pk)
    assert a.person_id == c1.person_id and c2.person_id not in (None, a.person_id)
    assert a.person.last_norm == "иванов"
    call_command("people_queue")
    assert not PersonMatch.objects.exists()   # пары «только инициалы» в очередь не идут


def test_people_screen_decide_and_undo(db, client):
    from django.contrib.auth import get_user_model
    from django.urls import reverse

    from apps.accounts.models import Profile
    a, c = athlete(), coach(middle="", dob=None)
    url = reverse("people:people")
    plain = get_user_model().objects.create_user("rep", password="x")
    client.force_login(plain)
    assert client.get(url).status_code == 403
    fed = get_user_model().objects.create_user("fed", password="x")
    Profile.objects.create(user=fed, role=Profile.Role.ADMIN)
    client.force_login(fed)
    page = client.get(url).content.decode()
    assert "Иванов Пётр Сергеевич" in page and NO_DATE in page
    m = PersonMatch.objects.get()
    client.post(reverse("people:decide", args=[m.pk]), {"action": "same"})
    c.refresh_from_db(), a.refresh_from_db()
    assert c.person_id == a.person_id
    other = Person.objects.get(merged_into__isnull=False)
    assert "Отменить" in client.get(url).content.decode()
    client.post(reverse("people:undo", args=[other.pk]))
    c.refresh_from_db()
    assert c.person_id == other.pk


def test_profiles_show_also_on_portal(db, client):
    from django.urls import reverse
    a, c = athlete(wa_url="https://worldathletics.org/athletes/belarus/x-1"), coach()      # без результатов карточка публично скрыта
    page = client.get(reverse("athletes:detail", args=[a.pk])).content.decode()
    assert "Также на портале" in page and reverse("athletes:coach", args=[c.pk]) in page
    page = client.get(reverse("athletes:coach", args=[c.pk])).content.decode()
    assert reverse("athletes:detail", args=[a.pk]) in page
    lone = coach(last="Сидоров")
    assert "Также на портале" not in client.get(reverse("athletes:coach", args=[lone.pk])).content.decode()
