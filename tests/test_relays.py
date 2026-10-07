"""Эстафеты: команда из 4 человек, смешанная 2 + 2, составы в заявке."""

from datetime import date

from django.urls import reverse

from apps.accounts.models import Region
from apps.athletes.models import Athlete, AthleteDocument
from apps.competitions.models import CompetitionEvent, Discipline
from apps.entries.models import Entry, EntryRow
from tests.test_entries_flow import setup  # noqa: F401


def _world(setup):
    comp = setup["comp"]
    age = comp.age_groups.get()
    men = CompetitionEvent.objects.create(competition=comp, discipline=Discipline.objects.get(code="relay-4x100"),
                                          age_group=age, sex="M")
    mixed = CompetitionEvent.objects.create(competition=comp, discipline=Discipline.objects.get(code="relay-mixed-4x100"),
                                            age_group=age, sex="X")
    brest = Region.objects.get(name="Брестская")
    girls = []
    for i in range(2):
        g = Athlete.objects.create(last_name=f"Бегунья{i}", first_name="Анна", sex="F", birth_date=date(2010, 5, 1 + i),
                                   region=brest, coaches_text="Тренеров И.И.")
        for kind in ("license", "nada"):
            AthleteDocument.objects.create(athlete=g, kind=kind, valid_until=date(2027, 12, 31))
        girls.append(g)
    return men, mixed, girls


def _entry(client, setup):
    client.force_login(setup["rep"])
    client.get(reverse("entries:start", args=[setup["comp"].pk]))
    return Entry.objects.get()


def test_relay_disciplines_exist_and_mixed_flag(db):
    codes = set(Discipline.objects.filter(group="relay").values_list("code", flat=True))
    assert {"relay-4x100", "relay-4x400", "relay-mixed-4x100", "relay-mixed-4x400", "relay-mixed-4x200-sh",
            "relay-4x200-sh"} <= codes
    assert Discipline.objects.get(code="relay-mixed-4x400").is_mixed and not Discipline.objects.get(code="relay-4x400").is_mixed


def test_save_men_relay_squad_and_sex_check(client, setup):
    men, mixed, girls = _world(setup)
    entry = _entry(client, setup)
    boys = setup["athletes"]
    url = reverse("entries:relay_save", args=[entry.pk, men.pk])
    response = client.post(url, {f"leg{i + 1}": boys[i].pk for i in range(4)})
    assert response.status_code == 200
    rows = entry.rows.filter(event=men).order_by("relay_leg")
    assert [(r.athlete_id, r.relay_leg, r.relay_team) for r in rows] == [(boys[i].pk, i + 1, 1) for i in range(4)]
    assert all(r.participation == "k" for r in rows)
    page = response.content.decode()
    assert "Эстафеты" in page and "этап 2" in page

    # девушка в мужскую эстафету нельзя, состав не меняется
    response = client.post(url, {"leg1": girls[0].pk, "leg2": boys[1].pk})
    assert "эстафета не для этого пола" in response.content.decode()
    assert entry.rows.filter(event=men, athlete=boys[0]).exists()

    # дубль спортсмена
    response = client.post(url, {"leg1": boys[0].pk, "leg2": boys[0].pk})
    assert "дважды" in response.content.decode()


def test_squad_must_have_four_and_mixed_two_plus_two(client, setup):
    men, mixed, girls = _world(setup)
    entry = _entry(client, setup)
    boys = setup["athletes"]
    from apps.entries.services import checks

    url = reverse("entries:relay_save", args=[entry.pk, mixed.pk])
    client.post(url, {"leg1": boys[0].pk, "leg2": girls[0].pk, "leg3": boys[1].pk})        # трое
    issues = checks.entry_issues(entry)
    assert any(i.code == "relay_squad" and "4 человека" in i.message for lst in issues.values() for i in lst)

    client.post(url, {"leg1": boys[0].pk, "leg2": boys[1].pk, "leg3": boys[2].pk, "leg4": girls[0].pk})  # 3 + 1
    issues = checks.entry_issues(entry)
    assert any(i.code == "relay_squad" and "2 мужчины и 2 женщины" in i.message for lst in issues.values() for i in lst)

    client.post(url, {"leg1": boys[0].pk, "leg2": girls[0].pk, "leg3": boys[1].pk, "leg4": girls[1].pk})  # м+ж+м+ж
    issues = checks.entry_issues(entry)
    assert not any(i.code == "relay_squad" for lst in issues.values() for i in lst)
    # очерёдность любая: ж+ж+м+м
    client.post(url, {"leg1": girls[0].pk, "leg2": girls[1].pk, "leg3": boys[0].pk, "leg4": boys[1].pk})
    assert not any(i.code == "relay_squad" for lst in checks.entry_issues(entry).values() for i in lst)
    assert entry.active_rows().filter(event=mixed).count() == 4


def test_clear_relay_and_other_team_cannot_edit(client, setup):
    men, mixed, girls = _world(setup)
    entry = _entry(client, setup)
    boys = setup["athletes"]
    client.post(reverse("entries:relay_save", args=[entry.pk, men.pk]), {f"leg{i + 1}": boys[i].pk for i in range(4)})
    assert entry.active_rows().filter(event=men).count() == 4
    client.post(reverse("entries:relay_clear", args=[entry.pk, men.pk]))
    assert not entry.active_rows().filter(event=men).exists()
    client.force_login(setup["other"])
    assert client.post(reverse("entries:relay_save", args=[entry.pk, men.pk]), {"leg1": boys[0].pk}).status_code == 403


def test_mixed_event_labels(db):
    from apps.competitions.models import AgeGroup, Competition

    comp = Competition.objects.create(name="К", city="Минск", start_date=date(2027, 1, 1), end_date=date(2027, 1, 1),
                                      entries_deadline="2026-12-01T00:00:00Z")
    sen = AgeGroup.objects.create(competition=comp, category="SEN", birth_year_to=2007)
    u18 = AgeGroup.objects.create(competition=comp, category="U18", birth_year_from=2010, birth_year_to=2011)
    ev = CompetitionEvent.objects.create(competition=comp, discipline=Discipline.objects.get(code="relay-mixed-4x400"),
                                         age_group=sen, sex="X")
    assert ev.short_label == "Смешанная эстафета 4×400 м"
    ev2 = CompetitionEvent.objects.create(competition=comp, discipline=Discipline.objects.get(code="relay-4x100"),
                                          age_group=u18, sex="M")
    assert ev2.short_label == "Эстафета 4×100 м М U18" and ev.full_label == "Смешанная эстафета 4×400 м Взрослые"
