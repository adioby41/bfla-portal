"""Эстафеты: вне предварительной заявки, состав из заявленных, подтверждение за час до старта, 4 человека, микс 2 + 2."""

from datetime import date, timedelta

from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import Region
from apps.athletes.models import Athlete, AthleteDocument
from apps.competitions.models import CompetitionEvent, Discipline
from apps.entries.models import Entry, EntryRow
from apps.entries.services import relays as relay_service
from tests.test_entries_flow import setup  # noqa: F401


def _world(setup, relay_start_in=timedelta(hours=5)):
    comp = setup["comp"]
    age = comp.age_groups.get()
    start = timezone.now() + relay_start_in
    men = CompetitionEvent.objects.create(competition=comp, discipline=Discipline.objects.get(code="relay-4x100"),
                                          age_group=age, sex="M", start_at=start)
    mixed = CompetitionEvent.objects.create(competition=comp, discipline=Discipline.objects.get(code="relay-mixed-4x100"),
                                            age_group=age, sex="X", start_at=start)
    run_f = CompetitionEvent.objects.create(competition=comp, discipline=Discipline.objects.get(code="run-60"),
                                            age_group=age, sex="F")
    brest = Region.objects.get(name="Брестская")
    girls = []
    for i in range(2):
        g = Athlete.objects.create(last_name=f"Бегунья{i}", first_name="Анна", sex="F", birth_date=date(2010, 5, 1 + i),
                                   region=brest, coaches_text="Тренеров И.И.")
        for kind in ("license", "nada"):
            AthleteDocument.objects.create(athlete=g, kind=kind, valid_until=date(2027, 12, 31))
        girls.append(g)
    return men, mixed, run_f, girls


def _submitted_entry(client, setup, run_f, girls, boys_count=4):
    """Предварительная заявка: мальчики на 60 м, девочки на 60 м Ж; эстафет в ней нет."""
    client.force_login(setup["rep"])
    client.get(reverse("entries:start", args=[setup["comp"].pk]))
    entry = Entry.objects.get()
    for a in setup["athletes"][:boys_count]:
        client.post(reverse("entries:add_row", args=[entry.pk]), {"athlete": a.pk, "event": setup["run60"].pk})
    for g in girls:
        client.post(reverse("entries:add_row", args=[entry.pk]), {"athlete": g.pk, "event": run_f.pk})
    for row in entry.rows.all():
        client.post(reverse("entries:update_row", args=[entry.pk, row.pk]), {"seed_result": "8.00"})
    client.post(reverse("entries:confirm", args=[entry.pk]), {"agree": "1"})
    entry.refresh_from_db()
    assert entry.status == Entry.Status.SUBMITTED
    return entry


def _post_squad(client, entry, event, athletes, **extra):
    data = {f"leg{i + 1}": a.pk for i, a in enumerate(athletes)}
    data.update(extra)
    return client.post(reverse("entries:relay_save", args=[entry.pk, event.pk]), data, follow=True)


def test_relay_disciplines_exist_and_mixed_flag(db):
    codes = set(Discipline.objects.filter(group="relay").values_list("code", flat=True))
    assert {"relay-4x100", "relay-4x400", "relay-mixed-4x100", "relay-mixed-4x400", "relay-mixed-4x200-sh",
            "relay-4x200-sh"} <= codes
    assert Discipline.objects.get(code="relay-mixed-4x400").is_mixed and not Discipline.objects.get(code="relay-4x400").is_mixed


def test_relays_are_not_part_of_the_preliminary_entry(client, setup):
    men, mixed, run_f, girls = _world(setup)
    entry = _submitted_entry(client, setup, run_f, girls)
    page = client.get(reverse("entries:builder", args=[entry.pk])).content.decode()
    assert "Эстафеты</a>" in page and "relay-card" not in page         # ссылка на отдельную страницу, редактора в заявке нет
    boys = setup["athletes"]
    _post_squad(client, entry, men, boys[:4])
    page = client.get(reverse("entries:builder", args=[entry.pk])).content.decode()
    assert "этап 1" not in page and "Не отправлена" not in page        # строки эстафеты не видны и не блокируют заявку
    assert not entry.active_rows().exclude(event__discipline__group="relay").filter(status="draft").exists()
    assert "Эстафеты: " in client.get(reverse("entries:relays", args=[entry.pk])).content.decode()


def test_squad_only_from_declared_athletes_then_confirm(client, setup):
    men, mixed, run_f, girls = _world(setup)
    entry = _submitted_entry(client, setup, run_f, girls, boys_count=3)   # в заявке трое из четырёх мальчиков
    boys = setup["athletes"]
    assert [a.pk for a in relay_service.eligible(entry, men)] == sorted(a.pk for a in boys[:3])

    page = _post_squad(client, entry, men, boys[:4]).content.decode()      # четвёртый не заявлен
    assert "не из заявленных" in page and not entry.active_rows().filter(event=men).exists()

    _post_squad(client, entry, men, boys[:3])                              # трое: сохранить можно, подтвердить нельзя
    assert relay_service.status(entry, men) == "draft"
    page = client.post(reverse("entries:relay_confirm", args=[entry.pk, men.pk]), follow=True).content.decode()
    assert "В эстафете 4 человека" in page and relay_service.status(entry, men) == "draft"
    assert all(r.status == "draft" for r in entry.active_rows().filter(event=men))   # неподтверждённая в старт не идёт


def test_confirm_complete_squads_men_and_mixed_two_plus_two(client, setup):
    men, mixed, run_f, girls = _world(setup)
    entry = _submitted_entry(client, setup, run_f, girls)
    boys = setup["athletes"]
    _post_squad(client, entry, men, boys[:4], confirm="1")
    assert relay_service.status(entry, men) == "confirmed"
    assert [(r.athlete_id, r.relay_leg, r.status) for r in relay_service.squad(entry, men)] == [
        (boys[i].pk, i + 1, "pending") for i in range(4)]
    assert EntryRow.entered(setup["comp"]).filter(event=men).count() == 4          # подтверждённая идёт в старт

    page = _post_squad(client, entry, mixed, [boys[0], boys[1], boys[2], girls[0]], confirm="1").content.decode()
    assert "2 мужчины и 2 женщины" in page and relay_service.status(entry, mixed) == "draft"
    _post_squad(client, entry, mixed, [girls[0], boys[0], girls[1], boys[1]], confirm="1")   # очерёдность любая
    assert relay_service.status(entry, mixed) == "confirmed"
    # девушки в мужскую эстафету не попадают
    assert girls[0].pk not in [a.pk for a in relay_service.eligible(entry, men)]


def test_deadline_one_hour_before_start_and_staff_exception(client, admin_client, setup):
    men, mixed, run_f, girls = _world(setup, relay_start_in=timedelta(minutes=30))   # до старта меньше часа
    entry = _submitted_entry(client, setup, run_f, girls)
    boys = setup["athletes"]
    assert client.post(reverse("entries:relay_save", args=[entry.pk, men.pk]), {"leg1": boys[0].pk}).status_code == 403
    page = client.get(reverse("entries:relays", args=[entry.pk])).content.decode()
    assert "Приём состава закрыт" in page
    # организатор и администратор могут и позже
    admin_client.post(reverse("entries:relay_save", args=[entry.pk, men.pk]),
                      {**{f"leg{i + 1}": boys[i].pk for i in range(4)}, "confirm": "1"})
    assert relay_service.status(entry, men) == "confirmed"

    men.start_at = timezone.now() + timedelta(hours=2)    # старт через два часа: команда может
    men.save()
    assert client.post(reverse("entries:relay_save", args=[entry.pk, men.pk]), {"leg1": boys[0].pk}).status_code == 302


def test_relay_requires_submitted_entry_and_other_team_forbidden(client, setup):
    men, mixed, run_f, girls = _world(setup)
    client.force_login(setup["rep"])
    client.get(reverse("entries:start", args=[setup["comp"].pk]))
    entry = Entry.objects.get()                                         # черновик, заявка не подана
    assert client.post(reverse("entries:relay_save", args=[entry.pk, men.pk]), {}).status_code == 403
    entry = _submitted_entry(client, setup, run_f, girls)
    client.force_login(setup["other"])
    assert client.get(reverse("entries:relays", args=[entry.pk])).status_code == 403
    assert client.post(reverse("entries:relay_save", args=[entry.pk, men.pk]), {}).status_code == 403


def test_organizer_sees_squads_of_all_teams(client, admin_client, setup):
    men, mixed, run_f, girls = _world(setup)
    entry = _submitted_entry(client, setup, run_f, girls)
    _post_squad(client, entry, men, setup["athletes"][:4], confirm="1")
    url = reverse("entries:competition_relays", args=[setup["comp"].pk])
    page = admin_client.get(url).content.decode()
    assert "Эстафетные команды" in page and "Брестская область" in page and "Подтверждён" in page
    assert "Бегун0" in page and "4×100" in page
    assert client.get(url).status_code == 403                           # представителю список всех команд закрыт
    assert url in admin_client.get(reverse("entries:organizer", args=[setup["comp"].pk])).content.decode()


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


def test_relay_start_list_evt_and_team_points(db, client, setup):
    """Старт эстафеты: команда в забеге одной строкой, состав в названии, в lynx.evt строка команды, очки в зачёт."""
    from apps.protocols.models import HeatEntry
    from apps.protocols.services import results_apply, start_lists
    from apps.scoring.services import standings

    men, mixed, run_f, girls = _world(setup)
    entry = _submitted_entry(client, setup, run_f, girls)
    boys = setup["athletes"][:4]
    relay_service.save(entry, men, boys)
    assert relay_service.confirm(entry, men) == ""
    start_lists.build_start(setup["comp"], seed=1)
    item = HeatEntry.objects.get(heat__event=men)
    assert item.is_relay and item.display_name.startswith("Брестская (") and boys[1].last_name in item.display_name
    evt = start_lists.competition_evt(setup["comp"])
    assert "Брестская 1" in evt
    item.result_value = 41
    item.save()
    results_apply.recompute_event(men)
    item.refresh_from_db()
    assert item.place == 1
    totals, _ = standings.standings(setup["comp"])
    assert any(s.result.relay for t in totals for s in t.counted)
