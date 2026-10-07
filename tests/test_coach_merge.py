"""Тренеры: полные ФИО в записи, подбор подходящего, поиск и объединение дублей, раздел «Правки»."""

from datetime import date

import pytest
from django.contrib.auth import get_user_model
from django.urls import reverse

from apps.accounts.models import Organization, Profile, Region
from apps.athletes.models import Athlete, AthleteChangeRequest, Coach
from apps.athletes.services import coach_tools
from apps.athletes.services.athletes_db import link_coaches
from apps.athletes.services.coaches import names_compatible, split_coaches


@pytest.mark.parametrize(
    "text, expected",
    [
        ("Чурило Андрей Викторович", [("Чурило", "Андрей", "Викторович")]),
        ("Тихон Иван Григорьевич, Шпак А.Г.", [("Тихон", "Иван", "Григорьевич"), ("Шпак", "А", "Г")]),
        ("Борисевич Давыдик", [("Борисевич", "", ""), ("Давыдик", "", "")]),  # «Д» тут не инициал
        ("Каптюх,Синицын ГМ, Смолич АА", [("Каптюх", "", ""), ("Синицын", "Г", "М"), ("Смолич", "А", "А")]),
    ],
)
def test_split_coaches_full_names(text, expected):
    assert split_coaches(text) == expected


def test_names_compatible():
    assert names_compatible("А", "В", "Андрей", "Викторович")
    assert names_compatible("", "", "Андрей", "Викторович")
    assert not names_compatible("А", "", "Д", "")
    assert not names_compatible("Андрей", "", "Александр", "")


@pytest.fixture
def world(db):
    brest = Region.objects.get(name="Брестская")
    athlete = Athlete.objects.create(last_name="Войткевич", first_name="Кирилл", sex="M", birth_date=date(2006, 1, 1),
                                     region=brest, coaches_text="Чурило Андрей Викторович")
    return {"brest": brest, "athlete": athlete}


def test_full_name_is_linked_and_upgrades_single_initial_coach(world):
    short = Coach.objects.create(last_name="Чурило", first_name="А", middle_name="В")
    assert link_coaches(world["athlete"]) == 1
    short.refresh_from_db()
    assert (short.first_name, short.middle_name) == ("Андрей", "Викторович")  # инициалы заменены полным именем
    assert list(world["athlete"].coaches.all()) == [short]
    assert Coach.objects.count() == 1


def test_ambiguous_candidates_create_new_coach(world):
    Coach.objects.create(last_name="Чурило", first_name="А", middle_name="")
    Coach.objects.create(last_name="Чурило", first_name="А", middle_name="В")
    link_coaches(world["athlete"])
    assert Coach.objects.filter(first_name="Андрей", middle_name="Викторович").count() == 1
    assert Coach.objects.count() == 3


def test_duplicate_groups_skip_different_people(world):
    Coach.objects.create(last_name="Кунац", first_name="Л", middle_name="В")
    Coach.objects.create(last_name="Кунац", first_name="Д", middle_name="А")  # другой человек
    a = Coach.objects.create(last_name="Чурило", first_name="А", middle_name="")
    b = Coach.objects.create(last_name="Чурило", first_name="А", middle_name="В")
    groups = coach_tools.duplicate_groups()
    assert [g["surname"] for g in groups] == ["Чурило"]
    assert set(g.pk for g in groups[0]["coaches"]) == {a.pk, b.pk}
    assert groups[0]["keep"].pk == b.pk  # самое полное ФИО


def test_merge_moves_athletes_and_sets_full_name(world):
    brest = world["brest"]
    a = Coach.objects.create(last_name="Чурило", first_name="А", middle_name="")
    b = Coach.objects.create(last_name="Чурило", first_name="А", middle_name="В", region=brest)
    other_athlete = Athlete.objects.create(last_name="Иванов", first_name="Пётр", sex="M",
                                           birth_date=date(2005, 5, 5), region=brest)
    other_athlete.coaches.add(a)
    world["athlete"].coaches.add(b)
    merged = coach_tools.merge_coaches(b, [a, b], first="Андрей", middle="Викторович")
    assert merged == 1
    assert not Coach.objects.filter(pk=a.pk).exists()
    b.refresh_from_db()
    assert (b.first_name, b.middle_name) == ("Андрей", "Викторович")
    assert set(b.athletes.all()) == {world["athlete"], other_athlete}


def test_federation_hub_tabs_and_merge(client, world):
    User = get_user_model()
    fed = User.objects.create_user("fed", password="x-test-123")
    Profile.objects.create(user=fed, role=Profile.Role.ADMIN)
    rep = User.objects.create_user("rep", password="x-test-123")
    Profile.objects.create(user=rep, organization=Organization.objects.get(name="Брестская область"))
    a = Coach.objects.create(last_name="Чурило", first_name="А", middle_name="")
    b = Coach.objects.create(last_name="Чурило", first_name="А", middle_name="В")
    AthleteChangeRequest.objects.create(athlete=world["athlete"], changes={
        "coaches_text": {"label": "тренеры", "old": "—", "new": "Чурило Андрей Викторович", "value": "x"}})

    client.force_login(rep)
    assert client.get(reverse("athletes:review")).status_code == 403
    assert client.post(reverse("athletes:merge_coaches"), {}).status_code == 403

    client.force_login(fed)
    url = reverse("athletes:review")
    page = client.get(url).content.decode()
    assert "Спортсмены (1)" in page and "Документы" in page and "Тренеры" in page
    assert "Правки спортсменов" not in page  # единый раздел, а не два пункта меню
    page = client.get(url, {"tab": "documents"}).content.decode()
    assert "Оплата членского" in page
    page = client.get(url, {"tab": "coaches"}).content.decode()
    assert "Чурило" in page and "Объединить" in page

    response = client.post(reverse("athletes:merge_coaches"), {
        "coach": [a.pk, b.pk], "keep": b.pk, "last": "Чурило", "first": "Андрей", "middle": "Викторович"})
    assert response.url.endswith("?tab=coaches")
    assert Coach.objects.filter(last_name="Чурило").count() == 1
    assert Coach.objects.get(last_name="Чурило").first_name == "Андрей"
    bad = client.post(reverse("athletes:merge_coaches"), {"coach": [b.pk], "keep": b.pk}, follow=True)
    assert "минимум двух тренеров" in bad.content.decode()


def test_admin_merge_action(admin_client, world):
    a = Coach.objects.create(last_name="Чурило", first_name="А", middle_name="")
    b = Coach.objects.create(last_name="Чурило", first_name="Андрей", middle_name="Викторович")
    admin_client.post(reverse("admin:athletes_coach_changelist"),
                      {"action": "merge_selected", "_selected_action": [a.pk, b.pk]})
    assert list(Coach.objects.filter(last_name="Чурило").values_list("first_name", flat=True)) == ["Андрей"]


def test_coach_full_name_and_private_birth_date(client, db):
    from datetime import date

    full = Coach.objects.create(last_name="Чурило", first_name="Андрей", middle_name="Викторович",
                                birth_date=date(1975, 3, 4))
    mixed = Coach.objects.create(last_name="Кунац", first_name="Леонид", middle_name="В")
    initials = Coach.objects.create(last_name="Шпак", first_name="А", middle_name="Г")
    assert (str(full), str(mixed), str(initials)) == ("Чурило Андрей Викторович", "Кунац Леонид В.", "Шпак А.Г.")
    page = client.get(reverse("athletes:coaches")).content.decode()
    assert "Чурило Андрей Викторович" in page and "Шпак А.Г." in page
    page = client.get(reverse("athletes:coach", args=[full.pk])).content.decode()
    assert "04.03.1975" not in page and "1975" not in page  # дата рождения тренера не публична

    # при объединении дата рождения не теряется
    other = Coach.objects.create(last_name="Чурило", first_name="А", middle_name="")
    coach_tools.merge_coaches(other, [other, full])
    other.refresh_from_db()
    assert other.birth_date == date(1975, 3, 4)
