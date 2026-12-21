"""Соревнование без заявок: участники из таблицы, вручную и из Lynx; операторы по PIN вводят результаты с телефона;
ручной ввод сразу в онлайне как неофициальный; участники без карточки не попадают в реестр и карточки."""

from datetime import date, datetime, timedelta
from decimal import Decimal as D

import pytest
from django.core.cache import cache
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import Region
from apps.athletes.models import Athlete
from apps.competitions.models import AgeGroup, Competition, CompetitionEvent, Discipline
from apps.entries.models import EntryRow
from apps.entries.services import open_start
from apps.live.models import Operator
from apps.live.services import board
from apps.lynx.services import field_stream as fs
from apps.lynx.services import finish_stream as finish
from apps.lynx.services import ingest
from apps.protocols.models import Heat, HeatEntry


@pytest.fixture(autouse=True)
def _clear_cache():
    cache.clear()


@pytest.fixture
def open_comp(db):
    tz = timezone.get_current_timezone()
    today = timezone.localdate()
    comp = Competition.objects.create(
        name="Открытые старты", city="Брест", season="outdoor", start_date=today, end_date=today,
        entries_deadline=timezone.now() - timedelta(days=1), entries_mode="open", team_scoring=False)
    sen = AgeGroup.objects.create(competition=comp, category="SEN")
    start = datetime.combine(today, datetime.min.time(), tzinfo=tz).replace(hour=10)
    for code, sex, hour in (("run-100", "M", 10), ("long-jump", "M", 11), ("high-jump", "F", 12)):
        CompetitionEvent.objects.create(competition=comp, discipline=Discipline.objects.get(code=code),
                                        age_group=sen, sex=sex, start_at=start.replace(hour=hour))
    return comp


def ev(comp, code):
    return comp.events.get(discipline__code=code)


TABLE = """Вид\tПол\tЗабег\tДорожка\t№\tФамилия\tИмя\tГод\tКоманда
100 м\tМ\t1\t3\t11\tИванов\tПётр\t2005\tСДЮШОР-3
100 м\tМ\t1\t4\t12\tПетров\tИван\t2006\tБрест
100 м\tМ\t2\t3\t13\tСидоров\tОлег\t2004\t
Прыжок в длину М\t\t\t\t11\tИванов\tПётр\t2005\t
Прыжок в высоту\tЖ\t\t\t21\tКозлова\tАнна\t\tМинск
Бег 5000 м\tМ\t\t\t\tНиктов\tНикто\t\t
100 м\tМ\t1\t5\t12\tКузнецов\tИлья\t2003\t"""


def test_import_from_pasted_table(open_comp):
    report = open_start.import_rows(open_comp, open_start.read_table(text=TABLE))
    assert report.added == 5
    assert any("Строка 7" in p and "не найден" in p for p in report.problems)        # нет такого вида
    assert any("Строка 8" in p and "№ 12 уже у Петров" in p for p in report.problems)  # номер занят
    run = ev(open_comp, "run-100")
    heats = list(run.heats.order_by("number"))
    assert [h.number for h in heats] == [1, 2] and {h.round for h in heats} == {Heat.Round.HEATS}  # два забега
    first = {i.athlete.last_name: i.position for i in heats[0].entries.select_related("athlete")}
    assert first == {"Иванов": 3, "Петров": 4}
    ivanov = Athlete.objects.get(last_name="Иванов")
    assert ivanov.is_guest and ivanov.birth_year == 2005
    # Иванов в двух видах: один спортсмен, один номер, команда из таблицы
    rows = EntryRow.objects.filter(athlete=ivanov)
    assert rows.count() == 2 and {r.bib for r in rows} == {11} and {r.team for r in rows} == {"СДЮШОР-3"}
    lj = ev(open_comp, "long-jump")
    assert lj.heats.get().round == Heat.Round.FINAL                 # техника: один поток, финал
    kozlova = Athlete.objects.get(last_name="Козлова")
    assert kozlova.birth_year is None and kozlova.sex == "F"
    assert open_comp.__class__.objects.get(pk=open_comp.pk).start_published_at is not None


def test_import_finds_athlete_from_federation_database(open_comp):
    brest = Region.objects.get(name="Брестская")
    known = Athlete.objects.create(last_name="Жигар", first_name="Никита", sex="M", birth_date=date(2003, 5, 1),
                                   region=brest)
    report = open_start.import_rows(open_comp, open_start.read_table(text="Вид\tФИО\tГод\n100 м М\tЖИГАР Никита\t2003"))
    assert report.added == 1 and report.from_db == 1
    row = EntryRow.objects.get(event=ev(open_comp, "run-100"))
    assert row.athlete == known and row.affiliation(open_comp) == "Брестская"


def test_open_mode_status_and_no_team_entries(open_comp, client):
    open_comp.start_date = open_comp.end_date = timezone.localdate() + timedelta(days=10)
    open_comp.entries_deadline = timezone.now() + timedelta(days=5)      # даже с открытым «приёмом»
    open_comp.save()
    assert not open_comp.entries_open() and open_comp.status_label() == "Скоро"
    page = client.get(reverse("competitions:detail", args=[open_comp.pk])).content.decode()
    assert "Без заявок" in page and "Приём до" not in page


def _operator(comp, *events, name="Сектор"):
    op = Operator.objects.create(competition=comp, name=name, pin=Operator.new_pin(comp))
    op.events.set(events)
    return op


def test_operator_pin_login_and_limits(open_comp, client):
    lj = ev(open_comp, "long-jump")
    op = _operator(open_comp, lj)
    home = reverse("live:op_home", args=[open_comp.pk])
    assert client.get(home).status_code == 302                         # без PIN на вход
    login = reverse("live:op_login", args=[open_comp.pk])
    assert "Неверный PIN" in client.post(login, {"pin": "000000" if op.pin != "000000" else "111111"}).content.decode()
    assert client.post(login, {"pin": op.pin}).status_code == 302
    page = client.get(home).content.decode()
    assert "Прыжок в длину" in page and "100 м" not in page             # только выданные виды
    run = ev(open_comp, "run-100")
    assert client.get(reverse("live:op_event", args=[open_comp.pk, run.pk])).status_code == 404
    op.pin = Operator.new_pin(open_comp)                                # новый PIN закрывает старые сессии
    op.save()
    assert client.get(home).status_code == 302


def test_pin_bruteforce_is_stopped(open_comp, client):
    op = _operator(open_comp)
    login = reverse("live:op_login", args=[open_comp.pk])
    wrong = "999999" if op.pin != "999999" else "888888"
    for _ in range(10):
        client.post(login, {"pin": wrong})
    page = client.post(login, {"pin": op.pin}).content.decode()
    assert "Слишком много неверных PIN" in page


def test_operator_pin_expires_after_competition(open_comp):
    op = _operator(open_comp)
    assert op.usable()
    open_comp.start_date = open_comp.end_date = timezone.localdate() - timedelta(days=3)
    open_comp.save()
    op.refresh_from_db()
    assert not op.usable()


def _login(client, comp, op):
    client.post(reverse("live:op_login", args=[comp.pk]), {"pin": op.pin})


def test_track_heat_entry_is_live_at_once(open_comp, client):
    open_start.import_rows(open_comp, open_start.read_table(text=TABLE))
    run = ev(open_comp, "run-100")
    op = _operator(open_comp, run)
    _login(client, open_comp, op)
    heat = run.heats.get(number=1)
    items = {i.athlete.last_name: i for i in heat.entries.select_related("athlete")}
    from apps.protocols.services.results_apply import fingerprint

    data = {f"time-{items['Иванов'].pk}": "10,851", f"time-{items['Петров'].pk}": "10.70",
            f"status-{items['Иванов'].pk}": "", f"status-{items['Петров'].pk}": "",
            f"seen-{items['Иванов'].pk}": fingerprint(items["Иванов"]), f"wind-h{heat.pk}": "+1.2"}
    page = client.post(reverse("live:op_save_heat", args=[open_comp.pk, run.pk, heat.pk]), data).content.decode()
    assert "сохранено" in page and f'id="op-heat-{heat.pk}"' in page          # в ответе только карточка забега
    ivanov = HeatEntry.objects.get(pk=items["Иванов"].pk)
    assert ivanov.result == "10.851" and ivanov.wind == D("1.2") and ivanov.place == 2   # тысячные как ввели
    # зрители видят сразу, «Идёт», с местами
    view = client.get(reverse("lynx:online_event", args=[open_comp.pk, run.pk])).content.decode()
    assert "10.86" in view and "(.851)" in view and "10.70" in view   # тысячные в скобках (Дима, 10.12)
    statuses = {(i["event"].pk, i["round"]): i["status"] for d in board.schedule(open_comp).values() for i in d}
    assert statuses[(run.pk, Heat.Round.HEATS)] == "live"
    later = timezone.now() + timedelta(minutes=6)
    statuses = {(i["event"].pk, i["round"]): i["status"] for d in board.schedule(open_comp, now=later).values() for i in d}
    assert statuses[(run.pk, Heat.Round.HEATS)] == "unofficial"
    assert board.round_leaders(run, Heat.Round.HEATS)[0]["name"] == "Петров Иван"


def test_one_field_save_keeps_the_rest(open_comp, client):
    """Сохраняется только пришедшее поле: реакция из Lynx и время соседа остаются как были."""
    open_start.import_rows(open_comp, open_start.read_table(text=TABLE))
    run = ev(open_comp, "run-100")
    _login(client, open_comp, _operator(open_comp))
    heat = run.heats.get(number=1)
    first, second = heat.entries.order_by("position")
    second.result_value, second.result, second.reaction = D("10.50"), "10.50", D("0.150")
    second.save()
    client.post(reverse("live:op_save_heat", args=[open_comp.pk, run.pk, heat.pk]), {f"time-{first.pk}": "10,9"})
    first.refresh_from_db()
    second.refresh_from_db()
    assert first.result == "10.90" and second.result_value == D("10.50") and second.reaction == D("0.150")


@pytest.mark.parametrize("text, shown", [("10,85", "10.85"), ("1,45,30", "1:45.30"), ("1.45.3", "1:45.30"),
                                         ("1.45,30", "1:45.30"), ("1:45.30", "1:45.30")])
def test_time_typed_on_phone(open_comp, client, text, shown):
    open_start.import_rows(open_comp, open_start.read_table(text=TABLE))
    run = ev(open_comp, "run-100")
    _login(client, open_comp, _operator(open_comp))
    heat = run.heats.get(number=2)
    item = heat.entries.get()
    client.post(reverse("live:op_save_heat", args=[open_comp.pk, run.pk, heat.pk]), {f"time-{item.pk}": text})
    item.refresh_from_db()
    assert item.result == shown


def test_field_attempts_from_phone(open_comp, client):
    open_start.import_rows(open_comp, open_start.read_table(text=TABLE))
    lj = ev(open_comp, "long-jump")
    _login(client, open_comp, _operator(open_comp, lj))
    item = HeatEntry.objects.get(heat__event=lj)
    url = reverse("live:op_save_item", args=[open_comp.pk, lj.pk, item.pk])
    client.post(url, {f"m-{item.pk}-1": "х", f"m-{item.pk}-2": "7,45", f"w-{item.pk}-2": "+0.4",
                      f"status-{item.pk}": ""})
    item.refresh_from_db()
    assert item.attempts[0]["m"] == "X" and item.result == "7.45" and item.place == 1
    # следующая попытка не стирает прежние
    client.post(url, {f"m-{item.pk}-3": "7,6", f"status-{item.pk}": ""})
    item.refresh_from_db()
    assert [a["m"] for a in item.attempts[:3]] == ["X", "7.45", "7.60"] and item.result == "7.60"   # «7,6» → 7.60
    client.post(url, {f"m-{item.pk}-4": "6", f"status-{item.pk}": ""})
    item.refresh_from_db()
    assert item.attempts[3]["m"] == "6.00"
    page = client.get(reverse("lynx:online_event", args=[open_comp.pk, lj.pk])).content.decode()
    assert "7.60" in page and "Иванов Пётр" in page
    assert reverse("athletes:detail", args=[item.athlete_id]) not in page   # без карточки: без ссылки


def test_high_jump_buttons_and_height_chips(open_comp, client):
    open_start.import_rows(open_comp, open_start.read_table(text=TABLE))
    hj = ev(open_comp, "high-jump")
    _login(client, open_comp, _operator(open_comp))
    item = HeatEntry.objects.get(heat__event=hj)
    heights = reverse("live:op_heights", args=[open_comp.pk, hj.pk])
    client.post(heights, {"add": "160"})                           # без точки: сантиметры
    client.post(heights, {"add": "1,65"})
    hj.refresh_from_db()
    assert hj.bar_heights == "1.60 1.65"
    url = reverse("live:op_save_item", args=[open_comp.pk, hj.pk, item.pk])
    page = client.get(reverse("live:op_event", args=[open_comp.pk, hj.pk])).content.decode()
    assert "сейчас прыгают на <b class=\"mono\">1.60</b>" in page
    for mark in ("X", "O"):
        client.post(url, {"mark": mark, "height": "1.60"})
    page = client.post(url, {"mark": "X", "height": "1.60"}).content.decode()   # высота уже взята: не принимаем
    assert "уже закончены" in page
    client.post(url, {"mark": "X", "height": "1.65"})
    client.post(url, {"mark": "r", "height": "1.65"})              # отказался
    item.refresh_from_db()
    assert item.attempts == {"1.60": "XO", "1.65": "Xr"} and item.result == "1.60"
    assert "выбыл" in client.get(reverse("live:op_event", args=[open_comp.pk, hj.pk])).content.decode()
    client.post(url, {"mark": "back", "height": "1.65"})            # ⌫ стирает последнюю отметку
    item.refresh_from_db()
    assert item.attempts["1.65"] == "X"
    page = client.post(heights, {"remove": "1.60"}).content.decode()   # на высоте есть попытки: не убираем
    assert "уже есть попытки" in page


def test_field_shows_current_attempt_and_final_order(open_comp, client):
    lj = ev(open_comp, "long-jump")
    names = "\n".join(f"Прыжок в длину М\tПрыгун{n}\tИван\t2005" for n in range(1, 11))
    open_start.import_rows(open_comp, open_start.read_table(text="Вид\tФамилия\tИмя\tГод\n" + names))
    _login(client, open_comp, _operator(open_comp))
    items = list(HeatEntry.objects.filter(heat__event=lj).order_by("position"))
    page_url = reverse("live:op_event", args=[open_comp.pk, lj.pk])
    url = lambda i: reverse("live:op_save_item", args=[open_comp.pk, lj.pk, i.pk])  # noqa: E731
    card = client.post(url(items[0]), {f"m-{items[0].pk}-1": "6,00"}).content.decode()
    assert f'name="m-{items[0].pk}-2"' in card and "Попытка 2" in card       # следующая попытка сама
    assert "Отсортировать на финал (8" not in client.get(page_url).content.decode()
    for n, item in enumerate(items):
        for a in (1, 2, 3):
            client.post(url(item), {f"m-{item.pk}-{a}": f"{5 + n / 10:.2f}"})
    page = client.get(page_url).content.decode()
    assert "Отсортировать на финал (8" in page
    final = client.get(page_url + "?final=1").content.decode()
    order = [final.index(f"Прыгун{n} ") for n in (3, 4, 10)]           # 8-е место первым, 1-е последним
    assert order == sorted(order) and "Не вошли в финал (2)" in final
    assert final.count("Попытка 4") == 8 and final.count("в финал не вошёл") == 2


def test_confirmed_round_is_locked_for_operators(open_comp, client):
    open_start.import_rows(open_comp, open_start.read_table(text=TABLE))
    lj = ev(open_comp, "long-jump")
    _login(client, open_comp, _operator(open_comp))
    item = HeatEntry.objects.get(heat__event=lj)
    lj.results_official_at = timezone.now()
    lj.save()
    page = client.post(reverse("live:op_save_item", args=[open_comp.pk, lj.pk, item.pk]),
                       {f"m-{item.pk}-1": "7.00", f"status-{item.pk}": ""}).content.decode()
    assert "уже утвердил" in page
    item.refresh_from_db()
    assert not item.attempts


def test_secretary_enters_without_pin(open_comp, admin_client):
    page = admin_client.get(reverse("live:op_home", args=[open_comp.pk])).content.decode()
    assert "доступны все виды" in page and "100 м" in page and "Прыжок в высоту" in page


def test_lynx_brings_participants(open_comp, settings):
    run = ev(open_comp, "run-100")
    run.lynx_number = 5
    run.save()
    lj = ev(open_comp, "long-jump")
    lj.lynx_number = 6
    lj.save()
    rows = [finish.FinishRow(None, "", 2, 31, "Орлов Павел", "Гомель", "", ""),
            finish.FinishRow(None, "", 3, 32, "ЛЕБЕДЕВ Денис", "", "", "")]
    ingest.apply_run(open_comp, finish.FinishRun(False, "100 м", "", 5, 1, 1, rows))
    heat = run.heats.get()
    assert heat.round == 1 and heat.number == 1
    got = {i.athlete.last_name: (i.position, i.entry_row.bib) for i in heat.entries.select_related("athlete", "entry_row")}
    assert got == {"Орлов": (2, 31), "Лебедев": (3, 32)}
    assert EntryRow.objects.get(bib=31).team == "Гомель"
    # повторный кадр того же забега никого не дублирует
    ingest.apply_run(open_comp, finish.FinishRun(False, "100 м", "", 5, 1, 1, rows + [rows[0]]))
    assert heat.entries.count() == 2
    # FieldLynx: спортсмен с номером из забега — тот же человек
    ingest.apply_row(open_comp, 1, fs.FieldRow(False, "Длина", 6, 1, 1, None, 1, 31, "Орлов Павел", "Гомель", "7.10", ""))
    item = HeatEntry.objects.get(heat__event=lj)
    assert item.athlete.last_name == "Орлов" and item.heat.round == Heat.Round.FINAL


def test_lynx_does_not_add_people_in_entries_mode(open_comp):
    open_comp.entries_mode = "entries"
    open_comp.save()
    run = ev(open_comp, "run-100")
    run.lynx_number = 5
    run.save()
    rows = [finish.FinishRow(None, "", 2, 31, "Орлов Павел", "Гомель", "", "")]
    ingest.apply_run(open_comp, finish.FinishRun(False, "100 м", "", 5, 1, 1, rows))
    assert not run.heats.exists()


def test_guests_have_no_public_card(open_comp, client):
    open_start.import_rows(open_comp, open_start.read_table(text=TABLE))
    guest = Athlete.objects.get(last_name="Сидоров")
    assert client.get(reverse("athletes:detail", args=[guest.pk])).status_code == 404
    assert "Сидоров" not in client.get(reverse("athletes:registry")).content.decode()


def test_secretary_pages(open_comp, admin_client):
    url = reverse("live:participants", args=[open_comp.pk])
    run = ev(open_comp, "run-100")
    admin_client.post(url, {"action": "add", "event": run.pk, "last": "Новиков", "first": "Ян", "year": "2001",
                            "bib": "77", "heat": "1", "lane": "5"})
    row = EntryRow.objects.get(athlete__last_name="Новиков")
    assert row.bib == 77 and HeatEntry.objects.get(entry_row=row).position == 5
    page = admin_client.get(url).content.decode()
    assert "Новиков Ян" in page and "без карточки" in page
    admin_client.post(url, {"action": "lynx", f"lynx-{run.pk}": "12"})
    run.refresh_from_db()
    assert run.lynx_number == 12
    admin_client.post(reverse("live:participants_remove", args=[open_comp.pk, row.pk]))
    assert not EntryRow.objects.filter(pk=row.pk).exists()
    assert admin_client.get(reverse("live:participants_template", args=[open_comp.pk])).status_code == 200
    ops = reverse("live:operators", args=[open_comp.pk])
    admin_client.post(ops, {"name": "Финиш", "events": [run.pk]})
    op = Operator.objects.get(name="Финиш")
    assert len(op.pin) == 6 and list(op.events.all()) == [run]
    admin_client.post(reverse("live:operator_action", args=[open_comp.pk, op.pk]), {"action": "toggle"})
    op.refresh_from_db()
    assert not op.active
    assert op.pin in admin_client.get(ops).content.decode()


def test_operator_pages_render(open_comp, client):
    open_start.import_rows(open_comp, open_start.read_table(text=TABLE))
    _login(client, open_comp, _operator(open_comp))
    for code in ("run-100", "long-jump", "high-jump"):
        page = client.get(reverse("live:op_event", args=[open_comp.pk, ev(open_comp, code).pk]))
        assert page.status_code == 200 and "op-card" in page.content.decode()


def test_participant_with_result_cannot_be_removed(open_comp):
    open_start.import_rows(open_comp, open_start.read_table(text=TABLE))
    item = HeatEntry.objects.get(heat__event=ev(open_comp, "long-jump"))
    item.status = "DNS"
    item.save()
    with pytest.raises(open_start.ParticipantError):
        open_start.remove_participant(item.entry_row)


# --- участники онлайна в базу федерации, только после проверки -------------------------------------------------

from apps.athletes.services import guests as guest_service  # noqa: E402


def _guest(open_comp, last="Сидоров", first="Олег"):
    open_start.import_rows(open_comp, open_start.read_table(text=TABLE))
    return Athlete.objects.get(last_name=last, first_name=first)


def test_guest_link_to_database_athlete(open_comp, admin_client):
    guest = _guest(open_comp)
    brest = Region.objects.get(name="Брестская")
    real = Athlete.objects.create(last_name="Сидоров", first_name="Олег", sex="M", birth_date=date(2004, 3, 3),
                                  region=brest)
    page = admin_client.get(reverse("athletes:review") + "?tab=online").content.decode()
    assert "Сидоров Олег" in page and "то же ФИО и год рождения" in page
    admin_client.post(reverse("athletes:guest_decide", args=[guest.pk]), {"action": "link", "athlete": real.pk})
    assert not Athlete.objects.filter(pk=guest.pk).exists()
    item = HeatEntry.objects.get(entry_row__athlete=real)
    assert item.athlete == real
    assert "Открытые старты" in admin_client.get(reverse("athletes:detail", args=[real.pk])).content.decode()


def test_guest_promotion_needs_checks(open_comp):
    guest = _guest(open_comp)
    brest = Region.objects.get(name="Брестская")
    with pytest.raises(guest_service.GuestError, match="полная дата"):
        guest_service.promote(guest, birth_date=None, region=brest)
    with pytest.raises(guest_service.GuestError, match="год рождения 2004"):
        guest_service.promote(guest, birth_date=date(2005, 1, 2), region=brest)
    with pytest.raises(guest_service.GuestError, match="принадлежность"):
        guest_service.promote(guest, birth_date=date(2004, 1, 2), region=None)
    twin = Athlete.objects.create(last_name="Сидоров", first_name="Олег", sex="M", birth_date=date(2004, 1, 2),
                                  region=brest)
    with pytest.raises(guest_service.GuestError, match="уже есть"):           # дубль создать нельзя
        guest_service.promote(guest, birth_date=date(2004, 1, 2), region=brest)
    twin.birth_date = date(2004, 9, 9)
    twin.save()
    with pytest.raises(guest_service.GuestError, match="похожий"):             # похожий: нужна отметка
        guest_service.promote(guest, birth_date=date(2004, 1, 2), region=brest)
    athlete = guest_service.promote(guest, birth_date=date(2004, 1, 2), region=brest, confirm_different=True)
    assert athlete.pk == guest.pk and athlete.status == "active" and athlete.region == brest
    assert guest not in guest_service.queue()


def test_guest_skip_leaves_queue(open_comp, admin_client):
    guest = _guest(open_comp)
    admin_client.post(reverse("athletes:guest_decide", args=[guest.pk]), {"action": "skip"})
    guest.refresh_from_db()
    assert guest.is_guest and guest not in guest_service.queue()


def test_test_competition_stays_out_of_athlete_database(open_comp, admin_client):
    open_comp.is_test = True
    open_comp.save()
    guest = _guest(open_comp)
    assert guest not in guest_service.queue()
    brest = Region.objects.get(name="Брестская")
    real = Athlete.objects.create(last_name="Сидоров", first_name="Олег", sex="M", birth_date=date(2004, 3, 3),
                                  region=brest)
    guest_service.link(guest, real)
    assert not list(admin_client.get(reverse("athletes:detail", args=[real.pk])).context["starts"])
    assert "Тестовое" in admin_client.get(reverse("competitions:detail", args=[open_comp.pk])).content.decode()


def test_header_online_button(open_comp, client, monkeypatch):
    # кнопка в шапке по расписанию дня (виды в 10, 11 и 12): смотрим в 11:00
    noon = timezone.make_aware(datetime.combine(timezone.localdate(), datetime.min.time()).replace(hour=11))
    monkeypatch.setattr(timezone, "now", lambda: noon)
    assert "nav-live" not in client.get("/").content.decode()         # старт не опубликован
    open_start.import_rows(open_comp, open_start.read_table(text=TABLE))  # без заявок старт публикуется сам
    page = client.get("/").content.decode()
    assert "nav-live" in page and reverse("lynx:online", args=[open_comp.pk]) in page
    assert page.index("nav-live") < page.index('id="site-menu"')          # сразу за логотипом, не в бургер-меню
    open_comp.published = False
    open_comp.save()
    assert "nav-live" not in client.get("/").content.decode()


# --- стартовые протоколы Lynx: загрузка и выгрузка ---------------------------------------------------------------

EVT = ("7,1,1,Бег 100 М,04.12.2026 10.00,,,,,1,7-1-1,,,,,,,,\n"
       ",41,3,Орлов,Павел,Гомель,,,,,,,02.03.2009,,,,,\n"
       ",42,4,Лебедев,Денис,Брест,,,,,,,,,,,,\n"
       "7,1,2,Бег 100 М,04.12.2026 10.05,,,,,1,7-1-2,,,,,,,,\n"
       ",43,2,Котов,Иван,Минск,,,,,,,,,,,,\n"
       "9,3,1,#L5 Прыжок в длину М,LJ1,1,04.12.2026 11.00,,,,,,\n"
       ",41,1,Орлов,Павел,Гомель,,,,,,,02.03.2009,,,,,\n"
       "99,3,1,Метание лопаты,04.12.2026 12.00,,,,,1,99-3-1,,,,,,,,\n")


def test_import_lynx_evt(open_comp, admin_client):
    run = ev(open_comp, "run-100")
    run.lynx_number = 7
    run.save()
    content = EVT.replace("\n", "\r\n").encode("utf-16")                 # как пишет FinishLynx
    admin_client.post(reverse("live:participants", args=[open_comp.pk]), {"action": "evt", "evt": _file(content)})
    heats = {(h.round, h.number): h for h in run.heats.all()}
    assert set(heats) == {(1, 1), (1, 2)}                                  # круг и забег как в Lynx
    lanes = {i.athlete.last_name: (i.position, i.entry_row.bib) for i in heats[(1, 1)].entries.select_related("athlete", "entry_row")}
    assert lanes == {"Орлов": (3, 41), "Лебедев": (4, 42)}
    orlov = Athlete.objects.get(last_name="Орлов")
    assert orlov.birth_year == 2009 and EntryRow.objects.filter(athlete=orlov).count() == 2   # бег и длина, один №
    lj = ev(open_comp, "long-jump")
    lj.refresh_from_db()
    assert lj.lynx_number == 9                                             # длина найдена по названию, номер записан
    report = open_start.import_evt(open_comp, EVT.encode("utf-8"))          # повторная загрузка: без дублей
    assert run.heats.get(number=1).entries.count() == 2
    assert any("Метание лопаты" in p for p in report.problems)


def test_download_lynx_evt_roundtrip(open_comp, admin_client):
    open_start.import_rows(open_comp, open_start.read_table(text=TABLE))
    response = admin_client.get(reverse("protocols:lynx_evt", args=[open_comp.pk]))
    text = response.content.decode("utf-16")
    assert "Иванов,Пётр,СДЮШОР-3" in text and "Козлова,Анна,Минск" in text
    parsed = __import__("apps.lynx.services.evt", fromlist=["parse_evt"]).parse_evt(text)
    assert {h.name for h in parsed} and sum(len(h.athletes) for h in parsed) == 5
    page = admin_client.get(reverse("live:participants", args=[open_comp.pk])).content.decode()
    assert "Скачать lynx.evt" in page and "Загрузить lynx.evt" in page


def _file(content: bytes):
    from django.core.files.uploadedfile import SimpleUploadedFile

    return SimpleUploadedFile("lynx.evt", content)


# --- эстафеты без заявок: команда как один участник -------------------------------------------------------------

def _relay(open_comp):
    sen = open_comp.age_groups.get()
    return CompetitionEvent.objects.create(competition=open_comp, discipline=Discipline.objects.get(code="relay-4x200-sh"),
                                           age_group=sen, sex="M", start_at=ev(open_comp, "run-100").start_at)


def test_relay_teams_as_individual_run(open_comp, client):
    relay = _relay(open_comp)
    table = "Вид\tПол\tЗабег\tДорожка\t№\tФамилия\tКоманда\nЭстафета 4×200 м шорт-трек\tМ\t1\t2\t501\tБрестская 1\t\n" \
            "Эстафета 4×200 м шорт-трек\tМ\t1\t3\t\t\tСДЮШОР-3\n"
    report = open_start.import_rows(open_comp, open_start.read_table(text=table))
    assert report.added == 2, report.problems
    names = {i.display_name: i.position for i in HeatEntry.objects.filter(heat__event=relay)}
    assert names == {"Брестская 1": 2, "СДЮШОР-3": 3}
    _login(client, open_comp, _operator(open_comp))
    heat = relay.heats.get()
    item = heat.entries.get(position=2)
    client.post(reverse("live:op_save_heat", args=[open_comp.pk, relay.pk, heat.pk]),
                {f"time-{item.pk}": "1:45.30", f"status-{item.pk}": ""})
    item.refresh_from_db()
    assert item.result == "1:45.30" and item.place == 1
    page = client.get(reverse("lynx:online_event", args=[open_comp.pk, relay.pk])).content.decode()
    assert "Брестская 1" in page and "1:45.30" in page
    assert not [g for g in guest_service.queue() if g.last_name == "Брестская 1"]   # команды не в «Из онлайна»
    # из Lynx: название команды целиком, без деления на фамилию и имя
    relay.lynx_number = 30
    relay.save()
    rows = [finish.FinishRow(None, "", 4, 77, "Гомельская 2", "Гомель", "", "")]
    ingest.apply_run(open_comp, finish.FinishRun(False, "4х200", "", 30, 3, 1, rows))
    assert HeatEntry.objects.filter(heat__event=relay, athlete__last_name="Гомельская 2").exists()


def test_program_shows_age_and_2000_short_track(open_comp, client):
    assert Discipline.objects.filter(code="run-2000-sh", short_track=True).exists()
    u18 = AgeGroup.objects.create(competition=open_comp, category="U18", birth_year_from=2010, birth_year_to=2011)
    CompetitionEvent.objects.create(competition=open_comp, discipline=Discipline.objects.get(code="run-2000-sh"),
                                    age_group=u18, sex="M", start_at=ev(open_comp, "run-100").start_at)
    open_comp.published = True
    open_comp.save()
    page = client.get(reverse("competitions:detail", args=[open_comp.pk]) + "?tab=program").content.decode()
    assert "2000 м шорт-трек" in page and '<b class="age-tag">U18</b>' in page


def test_status_chosen_on_phone_is_saved_and_shown(open_comp, client):
    open_start.import_rows(open_comp, open_start.read_table(text=TABLE))
    run = ev(open_comp, "run-100")
    _login(client, open_comp, _operator(open_comp))
    heat = run.heats.get(number=2)
    item = heat.entries.get()
    card = client.post(reverse("live:op_save_heat", args=[open_comp.pk, run.pk, heat.pk]),
                       {f"status-{item.pk}": "DQ"}).content.decode()
    item.refresh_from_db()
    assert item.status == "DQ" and '<option value="DQ" selected>' in card


@pytest.mark.parametrize("typed, stored", [("6", "6.00"), ("7,4", "7.40"), ("658", "6.58"), ("1777", "17.77"),
                                           ("8753", "87.53"), ("5.5.5", "5.55"), ("5,6,6", "5.66"), ("65", "65.00"),
                                           ("х", "X"), ("—", "-"), ("", "")])
def test_mark_typed_on_phone(typed, stored):
    from apps.protocols.services.results_apply import format_mark

    assert format_mark(typed) == stored


def test_nm_and_dns(open_comp, client, admin_client):
    names = "\n".join(f"Прыжок в длину М\tПрыгун{n}\tИван" for n in range(1, 4))
    open_start.import_rows(open_comp, open_start.read_table(text="Вид\tФамилия\tИмя\n" + names))
    lj = ev(open_comp, "long-jump")
    _login(client, open_comp, _operator(open_comp))
    a, b, c = HeatEntry.objects.filter(heat__event=lj).order_by("position")
    url = lambda i: reverse("live:op_save_item", args=[open_comp.pk, lj.pk, i.pk])  # noqa: E731
    client.post(url(a), {f"m-{a.pk}-1": "X", f"m-{a.pk}-2": "-"})
    a.refresh_from_db()
    assert a.result == ""                                   # попытки ещё не закончены
    client.post(url(a), {f"m-{a.pk}-3": "X"})
    a.refresh_from_db()
    assert a.result == "NM" and a.status == "" and a.place is None
    client.post(url(a), {f"m-{a.pk}-3": "6,10"})             # исправили попытку: результат вернулся
    a.refresh_from_db()
    assert a.result == "6.10"
    client.post(url(b), {f"m-{b.pk}-1": "5.00"})
    admin_client.post(reverse("protocols:confirm", args=[lj.pk]))
    c.refresh_from_db()
    assert c.status == "DNS"                                # без единой отметки при утверждении


def test_nm_in_high_jump(open_comp):
    from apps.protocols.services import results_apply

    open_start.import_rows(open_comp, open_start.read_table(text=TABLE))
    item = HeatEntry.objects.get(heat__event=ev(open_comp, "high-jump"))
    item.attempts = {"1.60": "-", "1.65": "XXX"}
    item.save()
    results_apply.recompute_event(item.heat.event)
    item.refresh_from_db()
    assert item.result == "NM"


def test_summary_lists_everyone_and_marks_qualifiers(open_comp, client):
    run = ev(open_comp, "run-100")
    run.multi_round = True
    run.advance_rules = [{"dest": "final", "place": 1, "time": 2}]
    run.round_plan = [{"dest": "final", "day": run.start_at.date().isoformat(), "time": "18:00"}]
    run.save()
    rows = ["Вид\tПол\tЗабег\tДорожка\tФамилия\tИмя"]
    for n in range(1, 11):
        rows.append(f"100 м\tМ\t{1 + n % 2}\t{n}\tБегун{n}\tИван")
    open_start.import_rows(open_comp, open_start.read_table(text="\n".join(rows)))
    _login(client, open_comp, _operator(open_comp))
    times = {1: "11.00", 2: "10.50", 3: "10.90", 4: "10.60", 5: "10.95", 6: "", 7: "10.70", 8: "", 9: "10.80"}

    def save(heats, blank=()):
        for heat in heats:
            data = {}
            for item in heat.entries.select_related("athlete"):
                n = int(item.athlete.last_name.removeprefix("Бегун"))
                data[f"time-{item.pk}"] = "" if n in blank else times.get(n, "")
                if n in (6, 8, 10):
                    data[f"status-{item.pk}"] = {10: "DNS"}.get(n, "DNF")
            client.post(reverse("live:op_save_heat", args=[open_comp.pk, run.pk, heat.pk]), data)

    first, second = run.heats.order_by("number")
    save([first])                                          # пробежал только первый забег: q по времени ещё рано
    quals = {r["name"]: r["qual"] for r in board.event_view(run)["rounds"][0]["summary"] if r["qual"]}
    assert "q" not in quals.values() and set(quals.values()) <= {"Q"}
    save([second], blank=(9,))                             # во втором у одного нет результата — забег не окончен
    assert "q" not in {r["qual"] for r in board.event_view(run)["rounds"][0]["summary"]}
    save([second])
    view = board.event_view(run)
    summary = view["rounds"][0]["summary"]
    assert len(summary) == 10 and [r["overall"] for r in summary][-3:] == [None, None, None]   # все, без обрезки
    quals = {r["name"]: r["qual"] for r in summary if r["qual"]}
    # Q: победители забегов (Бегун2 10.50 в первом, Бегун7 10.70 во втором), q: два лучших из остальных (10.60, 10.80)
    assert quals == {"Бегун2 Иван": "Q", "Бегун7 Иван": "Q", "Бегун4 Иван": "q", "Бегун9 Иван": "q"}


def test_viewers_see_planned_heights(open_comp, client):
    open_start.import_rows(open_comp, open_start.read_table(text=TABLE))
    hj = ev(open_comp, "high-jump")
    hj.bar_heights = "1.60 1.70 1.80 1.86"
    hj.save()
    item = HeatEntry.objects.get(heat__event=hj)
    item.attempts = {"1.60": "XO"}
    item.save()
    from apps.protocols.services import results_apply

    results_apply.recompute_event(hj)
    page = client.get(reverse("lynx:online_event", args=[open_comp.pk, hj.pk])).content.decode()
    for h in ("1.60", "1.70"):      # прыгали 1.60 и одна следующая; дальше подъём не показываем (Дима, 21.12.2026)
        assert f">{h}</th>" in page or f'ol-bar-now">{h}</th>' in page
    assert ">1.80</th>" not in page and ">1.86</th>" not in page
    assert "Подъём планки" in page and "сейчас <b class=\"mono\">1.70</b>" in page


def test_high_jump_out_goes_down(open_comp, client):
    rows = "Вид\tПол\tФамилия\tИмя\n" + "\n".join(f"Прыжок в высоту\tЖ\tПрыгунья{n}\tАнна" for n in range(1, 4))
    open_start.import_rows(open_comp, open_start.read_table(text=rows))
    hj = ev(open_comp, "high-jump")
    hj.bar_heights = "1.40"
    hj.save()
    _login(client, open_comp, _operator(open_comp))
    first = HeatEntry.objects.filter(heat__event=hj).order_by("position").first()
    url = reverse("live:op_save_item", args=[open_comp.pk, hj.pk, first.pk])
    for _ in range(3):
        page = client.post(url, {"mark": "X", "height": "1.40"}).content.decode()
    assert "Выбыли (1)" in page
    assert page.index("Прыгунья2") < page.index("Выбыли") < page.index("Прыгунья1")   # выбывшая внизу


def test_jump_off_for_first_place(open_comp, client):
    from apps.protocols.services import results_apply

    rows = "Вид\tПол\tФамилия\tИмя\n" + "\n".join(f"Прыжок в высоту\tЖ\t{n}\tАнна" for n in ("Первая", "Вторая", "Третья"))
    open_start.import_rows(open_comp, open_start.read_table(text=rows))
    hj = ev(open_comp, "high-jump")
    hj.bar_heights = "1.70 1.80 1.86 1.90"
    hj.save()
    a, b, c = HeatEntry.objects.filter(heat__event=hj).order_by("position")
    a.attempts = {"1.70": "O", "1.80": "O", "1.86": "O", "1.90": "XXX"}
    b.attempts = {"1.70": "O", "1.80": "-", "1.86": "O", "1.90": "XXX"}
    c.attempts = {"1.70": "O", "1.80": "XXX"}
    for i in (a, b, c):
        i.save()
    results_apply.recompute_event(hj)
    _login(client, open_comp, _operator(open_comp))
    page = client.get(reverse("live:op_event", args=[open_comp.pk, hj.pk])).content.decode()
    assert "Перепрыжка за 1 место" in page and 'value="1.90"' in page       # первая высота: следующая по подъёму
    url = lambda i: reverse("live:op_save_item", args=[open_comp.pk, hj.pk, i.pk])  # noqa: E731
    client.post(url(a), {"jo_mark": "X", "jo_height": "1.90"})
    page = client.post(url(b), {"jo_mark": "X", "jo_height": "1.90"}).content.decode()
    assert 'value="1.88"' in page                                            # обе не взяли: ниже на 2 см
    client.post(url(a), {"jo_mark": "O", "jo_height": "188"})
    client.post(url(b), {"jo_mark": "X", "jo_height": "1.88"})
    a.refresh_from_db()
    b.refresh_from_db()
    assert (a.place, b.place) == (1, 2) and a.jump_off == "1.90X 1.88O"
    view = client.get(reverse("lynx:online_event", args=[open_comp.pk, hj.pk])).content.decode()
    assert "перепрыжка: 1.90 X, 1.88 O" in view


def test_operator_screen_refresh_partial(open_comp, client):
    open_start.import_rows(open_comp, open_start.read_table(text=TABLE))
    _login(client, open_comp, _operator(open_comp))
    url = reverse("live:op_event", args=[open_comp.pk, ev(open_comp, "run-100").pk])
    full = client.get(url).content.decode()
    part = client.get(url, HTTP_HX_REQUEST="true").content.decode()
    assert 'data-ws="/ws/online/' in full and "<html" not in part and "op-card" in part


def test_thousandths_typed_are_kept(open_comp, client):
    open_start.import_rows(open_comp, open_start.read_table(text=TABLE))
    run = ev(open_comp, "run-100")
    _login(client, open_comp, _operator(open_comp))
    heat = run.heats.get(number=1)
    a, b = heat.entries.order_by("position")
    url = reverse("live:op_save_heat", args=[open_comp.pk, run.pk, heat.pk])
    client.post(url, {f"time-{a.pk}": "10,851", f"time-{b.pk}": "10.85"})
    a.refresh_from_db()
    b.refresh_from_db()
    assert a.result == "10.851" and b.result == "10.85" and (b.place, a.place) == (1, 2)
    client.post(url, {f"time-{a.pk}": "10.86"})                     # переписали с сотыми: снова сотые
    a.refresh_from_db()
    assert a.result == "10.86" and not a.thousandths


def test_on_sector_highlight_for_manual_input(open_comp, client):
    names = "\n".join(f"Прыжок в длину М\tПрыгун{n}\tИван" for n in range(1, 4))
    open_start.import_rows(open_comp, open_start.read_table(text="Вид\tФамилия\tИмя\n" + names))
    lj = ev(open_comp, "long-jump")
    _login(client, open_comp, _operator(open_comp))
    a, b, c = HeatEntry.objects.filter(heat__event=lj).order_by("position")
    url = lambda i: reverse("live:op_save_item", args=[open_comp.pk, lj.pk, i.pk])  # noqa: E731
    client.post(url(a), {f"m-{a.pk}-1": "6.10"})
    rows = board.event_view(lj)["rounds"][0]["blocks"][0]["rows"]
    states = {r["name"]: r["state"] for r in rows}
    assert states["Прыгун2 Иван"] == "now" and states["Прыгун3 Иван"] == "next" and states["Прыгун1 Иван"] == ""
    page = client.get(reverse("lynx:online_event", args=[open_comp.pk, lj.pk])).content.decode()
    assert "в секторе" in page and "следом" in page
    for i in (b, c):
        client.post(url(i), {f"m-{i.pk}-1": "X"})
    states = {r["name"]: r["state"] for r in board.event_view(lj)["rounds"][0]["blocks"][0]["rows"]}
    assert states["Прыгун1 Иван"] == "now" and states["Прыгун2 Иван"] == "next"     # второй круг попыток


def test_on_sector_highlight_high_jump(open_comp, client):
    rows = "Вид\tПол\tФамилия\tИмя\n" + "\n".join(f"Прыжок в высоту\tЖ\tПрыгунья{n}\tАнна" for n in range(1, 4))
    open_start.import_rows(open_comp, open_start.read_table(text=rows))
    hj = ev(open_comp, "high-jump")
    hj.bar_heights = "1.40 1.45"
    hj.save()
    _login(client, open_comp, _operator(open_comp))
    a, b, c = HeatEntry.objects.filter(heat__event=hj).order_by("position")
    url = lambda i: reverse("live:op_save_item", args=[open_comp.pk, hj.pk, i.pk])  # noqa: E731
    client.post(url(a), {"mark": "O", "height": "1.40"})
    client.post(url(b), {"mark": "X", "height": "1.40"})
    states = {r["name"]: r["state"] for r in board.event_view(hj)["rounds"][0]["blocks"][0]["rows"]}
    # на 1.40: третья ещё не прыгала (0 попыток) — в секторе, вторая (1 попытка) — следом; первая взяла
    assert states["Прыгунья3 Анна"] == "now" and states["Прыгунья2 Анна"] == "next" and states["Прыгунья1 Анна"] == ""


def test_high_jump_start_height(open_comp, client):
    rows = "Вид\tПол\tФамилия\tИмя\n" + "\n".join(f"Прыжок в высоту\tЖ\tПрыгунья{n}\tАнна" for n in range(1, 3))
    open_start.import_rows(open_comp, open_start.read_table(text=rows))
    hj = ev(open_comp, "high-jump")
    hj.bar_heights = "1.40 1.45 1.50"
    hj.save()
    _login(client, open_comp, _operator(open_comp))
    a, b = HeatEntry.objects.filter(heat__event=hj).order_by("position")
    url = reverse("live:op_save_item", args=[open_comp.pk, hj.pk, a.pk])
    client.post(url, {"start_height": "150"})
    a.refresh_from_db()
    assert a.attempts == {"1.40": "-", "1.45": "-"}
    client.post(url, {"start_height": "1.55"})                         # высоты 1.55 не было: добавится
    a.refresh_from_db()
    hj.refresh_from_db()
    assert "1.55" in hj.bar_heights and a.attempts.get("1.50") == "-"
    client.post(url, {"start_height": "1.45"})                         # опустили: пропуски выше сняты
    a.refresh_from_db()
    assert a.attempts.get("1.40") == "-" and not a.attempts.get("1.45") and not a.attempts.get("1.50")
    # на 1.40 в секторе вторая, первая начинает с 1.45 и не мешает
    states = {r["name"]: r["state"] for r in board.event_view(hj)["rounds"][0]["blocks"][0]["rows"]}
    client.post(reverse("live:op_save_item", args=[open_comp.pk, hj.pk, b.pk]), {"mark": "X", "height": "1.40"})
    states = {r["name"]: r["state"] for r in board.event_view(hj)["rounds"][0]["blocks"][0]["rows"]}
    assert states["Прыгунья2 Анна"] == "now" and states["Прыгунья1 Анна"] == ""


def test_operator_sees_sector_queue(open_comp, client):
    names = "\n".join(f"Прыжок в длину М\tПрыгун{n}\tИван" for n in range(1, 5))
    open_start.import_rows(open_comp, open_start.read_table(text="Вид\tФамилия\tИмя\n" + names))
    lj = ev(open_comp, "long-jump")
    _login(client, open_comp, _operator(open_comp))
    a = HeatEntry.objects.filter(heat__event=lj).order_by("position").first()
    page = client.get(reverse("live:op_event", args=[open_comp.pk, lj.pk])).content.decode()
    assert "Сейчас: <b>Прыгун1 Иван</b>" in page and "Готовится: <b>Прыгун2 Иван</b>" in page
    assert "Следом: <b>Прыгун3 Иван</b>" in page and 'q-now' in page
    page = client.post(reverse("live:op_save_item", args=[open_comp.pk, lj.pk, a.pk]),
                       {f"m-{a.pk}-1": "X"}).content.decode()                   # ввели — очередь сдвинулась
    assert "Сейчас: <b>Прыгун2 Иван</b>" in page and "Следом: <b>Прыгун4 Иван</b>" in page
    assert page.count('hx-swap-oob') == 0


def test_lynx_evt_lists_all_events_even_empty(open_comp, admin_client):
    run = ev(open_comp, "run-100")
    run.multi_round = True
    run.round_plan = [{"dest": "final", "day": run.start_at.date().isoformat(), "time": "18:00"}]
    run.save()
    text = admin_client.get(reverse("protocols:lynx_evt", args=[open_comp.pk]) + "?kind=track").content.decode("utf-16")
    lines = [l for l in text.splitlines() if l and not l.startswith(",")]
    run.refresh_from_db()
    assert run.lynx_number                                     # номер Lynx присвоен при выгрузке
    assert any(l.startswith(f"{run.lynx_number},1,1,") for l in lines)          # забеги, пусто
    assert any(l.startswith(f"{run.lynx_number},3,1,") and "18.00" in l for l in lines)   # финал по программе
    field = admin_client.get(reverse("protocols:lynx_evt", args=[open_comp.pk]) + "?kind=field").content.decode("utf-16")
    assert ",LJ1," in field and ",HJ1," in field                      # длина и высота, хоть и без участников


def test_record_and_season_leader_by_age_group(db):
    from apps.athletes.models import NationalRecord, SeasonBest
    from apps.athletes.services import records

    today = timezone.localdate()
    comp = Competition.objects.create(name="Юношеский турнир", city="Брест", season="indoor", start_date=today,
                                      end_date=today, entries_deadline=timezone.now(), entries_mode="open",
                                      team_scoring=False)
    u18 = AgeGroup.objects.create(competition=comp, category="U18", birth_year_from=today.year - 16,
                                  birth_year_to=today.year - 15)
    u16 = AgeGroup.objects.create(competition=comp, category="U16")
    lj = Discipline.objects.get(code="long-jump")
    e18 = CompetitionEvent.objects.create(competition=comp, discipline=lj, age_group=u18, sex="M")
    e16 = CompetitionEvent.objects.create(competition=comp, discipline=lj, age_group=u16, sex="M")
    NationalRecord.objects.create(category="RB", sex="M", source_name="прыжок в длину", discipline=lj, result="8.38")
    NationalRecord.objects.create(category="U18", sex="M", source_name="прыжок в длину", discipline=lj, result="7.66")
    region = Region.objects.first() or Region.objects.create(name="Брестская")

    def athlete(last, year, result):
        a = Athlete.objects.create(last_name=last, first_name="Иван", sex="M", birth_date=date(year, 3, 1),
                                   region=region)
        SeasonBest.objects.create(athlete=a, discipline=lj, result=result, date=today.replace(month=1, day=10))

    athlete("Взрослый", today.year - 25, "7.90")
    athlete("Юноша", today.year - 16, "7.10")
    athlete("Младший", today.year - 14, "6.80")

    assert records.record_label(records.record_for_event(e18)) == "Высшее национальное достижение РБ U18"
    assert records.record_text(records.record_for_event(e18)).startswith("7.66")
    assert records.record_label(records.record_for_event(e16)) == "Высшее национальное достижение РБ U18"
    assert records.season_best_text(e18) == "7.10 Юноша Иван"
    assert records.season_best_text(e16) == "6.80 Младший Иван"
    assert records.season_label(e16) == "Лучший результат сезона U16"


def test_timed_final_places_inside_each_heat_and_overall_in_summary(open_comp, client):
    run = ev(open_comp, "run-100")
    rows = ["Вид\tПол\tЗабег\tДорожка\tФамилия\tИмя"]
    for n in range(1, 7):
        rows.append(f"100 м\tМ\t{1 + n % 2}\t{n}\tБегун{n}\tИван")
    open_start.import_rows(open_comp, open_start.read_table(text="\n".join(rows)))
    _login(client, open_comp, _operator(open_comp))
    times = {1: "11.00", 2: "10.50", 3: "10.90", 4: "10.60", 5: "10.95", 6: "10.40"}
    for heat in run.heats.all():
        data = {f"time-{i.pk}": times[int(i.athlete.last_name.removeprefix("Бегун"))]
                for i in heat.entries.select_related("athlete")}
        client.post(reverse("live:op_save_heat", args=[open_comp.pk, run.pk, heat.pk]), data)
    rnd = board.event_view(run)["rounds"][0]
    for block in rnd["blocks"]:
        assert sorted(r["place"] for r in block["rows"]) == [1, 2, 3]
    assert [(r["name"], r["overall"]) for r in rnd["summary"]][:2] == [("Бегун6 Иван", 1), ("Бегун2 Иван", 2)]


def test_athlete_card_hides_unpublished_competitions(open_comp, client):
    open_start.import_rows(open_comp, open_start.read_table(text=TABLE))
    real = Athlete.objects.create(last_name="Настоящий", first_name="Пётр", sex="M", birth_date=date(2004, 1, 1),
                                  region=Region.objects.first())
    row = EntryRow.objects.filter(entry__competition=open_comp).first()
    row.athlete = real
    row.save()
    url = reverse("athletes:detail", args=[real.pk])
    open_comp.published = True
    open_comp.save()
    assert "Открытые старты" in client.get(url).content.decode()
    open_comp.published = False
    open_comp.save()
    assert "Открытые старты" not in client.get(url).content.decode()


def test_status_with_result_only_dq(open_comp, client):
    open_start.import_rows(open_comp, open_start.read_table(text=TABLE))
    _login(client, open_comp, _operator(open_comp))
    run = ev(open_comp, "run-100")
    heat = run.heats.first()
    item = heat.entries.first()
    url = reverse("live:op_save_heat", args=[open_comp.pk, run.pk, heat.pk])
    client.post(url, {f"time-{item.pk}": "10.80"})
    page = client.post(url, {f"status-{item.pk}": "DNF"}).content.decode()
    item.refresh_from_db()
    assert item.status == "" and "можно только DQ" in page
    client.post(url, {f"status-{item.pk}": "DQ"})
    item.refresh_from_db()
    assert item.status == "DQ"

    lj = ev(open_comp, "long-jump")
    jumper = HeatEntry.objects.get(heat__event=lj)
    item_url = reverse("live:op_save_item", args=[open_comp.pk, lj.pk, jumper.pk])
    client.post(item_url, {f"m-{jumper.pk}-1": "X", f"m-{jumper.pk}-2": "5.53"})
    page = client.post(item_url, {f"status-{jumper.pk}": "DNS"}).content.decode()
    jumper.refresh_from_db()
    assert jumper.status == "" and "можно только DQ" in page
    assert 'value="DNS"' not in page and 'value="DQ"' in page


def test_operators_page_has_event_filter(open_comp, admin_client):
    page = admin_client.get(reverse("live:operators", args=[open_comp.pk])).content.decode()
    assert 'id="op-filter-q"' in page and 'data-f="disc"' in page and 'data-v="Прыжок в длину"' in page
    assert 'data-f="sex"' in page and 'data-kind="Прыжки"' in page and "operator_filter.js" in page


def test_entering_result_clears_dns_but_keeps_dq(open_comp, client):
    open_start.import_rows(open_comp, open_start.read_table(text=TABLE))
    _login(client, open_comp, _operator(open_comp))
    lj = ev(open_comp, "long-jump")
    jumper = HeatEntry.objects.get(heat__event=lj)
    url = reverse("live:op_save_item", args=[open_comp.pk, lj.pk, jumper.pk])
    client.post(url, {f"status-{jumper.pk}": "DNS"})
    client.post(url, {f"m-{jumper.pk}-1": "1.11"})
    jumper.refresh_from_db()
    assert jumper.status == "" and jumper.result == "1.11"

    run = ev(open_comp, "run-100")
    heat = run.heats.first()
    a, b = list(heat.entries.all())[:2]
    heat_url = reverse("live:op_save_heat", args=[open_comp.pk, run.pk, heat.pk])
    client.post(heat_url, {f"status-{a.pk}": "DNF"})
    client.post(heat_url, {f"time-{a.pk}": "11.20"})
    client.post(heat_url, {f"time-{b.pk}": "11.30"})
    client.post(heat_url, {f"status-{b.pk}": "DQ"})
    client.post(heat_url, {f"time-{b.pk}": "11.25"})
    a.refresh_from_db()
    b.refresh_from_db()
    assert a.status == "" and a.result_value is not None
    assert b.status == "DQ"


def test_statuses_go_to_bottom_nm_before_dns(open_comp, client):
    rows = ["Вид\tПол\tФамилия\tИмя\t№"] + [f"Прыжок в длину\tМ\tПрыгун{n}\tИван\t{30 + n}" for n in range(1, 5)]
    open_start.import_rows(open_comp, open_start.read_table(text="\n".join(rows)))
    _login(client, open_comp, _operator(open_comp))
    lj = ev(open_comp, "long-jump")
    items = {i.athlete.last_name: i for i in HeatEntry.objects.filter(heat__event=lj).select_related("athlete")}
    url = lambda i: reverse("live:op_save_item", args=[open_comp.pk, lj.pk, i.pk])  # noqa: E731
    first = items["Прыгун1"]
    client.post(url(first), {f"status-{first.pk}": "DNS"})
    nm = items["Прыгун2"]
    client.post(url(nm), {f"m-{nm.pk}-1": "X", f"m-{nm.pk}-2": "X", f"m-{nm.pk}-3": "X"})
    ok = items["Прыгун3"]
    client.post(url(ok), {f"m-{ok.pk}-1": "6.10"})
    names = [r["name"] for r in board.event_view(lj)["rounds"][0]["blocks"][0]["rows"]]
    assert names[0] == "Прыгун3 Иван" and names[-2:] == ["Прыгун2 Иван", "Прыгун1 Иван"]
    page = client.get(reverse("live:op_event", args=[open_comp.pk, lj.pk])).content.decode()
    assert page.index("Прыгун4") < page.index("Прыгун1")


def test_lynx_thousandths_shown_only_to_split_hundredth_ties(open_comp):
    from apps.lynx.models import LiveRun
    from apps.lynx.services import ingest as lynx_ingest
    from apps.protocols.services.results import split_by_thousandths

    assert split_by_thousandths({1: D("8.123"), 2: D("8.124"), 3: D("8.22"), 4: D("8")}) == {1, 2}
    assert split_by_thousandths({1: D("8.121"), 2: D("8.13")}) == {1, 2}
    assert split_by_thousandths({1: D("8.13"), 2: D("8.13")}) == set()      # одинаковые и в тысячных: равенство
    assert board._time_text("8.123", None, thousandths=True) == "8.123"
    assert board._time_text("8.123", None) == "8.13"

    open_start.import_rows(open_comp, open_start.read_table(text=TABLE))
    run = ev(open_comp, "run-100")
    run.lynx_number = 5
    run.save()
    heat = run.heats.get(number=1)
    bibs = [i.entry_row.bib for i in heat.entries.select_related("entry_row")]
    times = ["8.123", "8.124", "8.5"]
    rows = [{"bib": b, "time": t, "status": "", "place": n, "lane": n, "name": "", "team": "", "reaction": ""}
            for n, (b, t) in enumerate(zip(bibs, times), 1)]
    lr = LiveRun.objects.create(competition=open_comp, event=run, event_no=5, round=heat.round, heat=1,
                                finished=True, rows=rows)
    lynx_ingest.approve_run(lr)
    shown = {i.entry_row.bib: i.result for i in heat.entries.select_related("entry_row")}
    assert [shown[b] for b in bibs] == ["8.123", "8.124", "8.50"][:len(bibs)]
    places = {i.entry_row.bib: i.place for i in heat.entries.select_related("entry_row")}
    assert places[bibs[0]] < places[bibs[1]]


def test_guests_bulk_link_exact_and_skip_all_by_competition(open_comp, admin_client):
    from apps.athletes.services import guests

    region = Region.objects.first() or Region.objects.create(name="Брестская")
    open_start.import_rows(open_comp, open_start.read_table(text=TABLE))
    page = admin_client.get(reverse("athletes:review") + f"?tab=online&comp={open_comp.pk}").content.decode()
    assert "Не переносить всех" in page and "Связать всех с точным совпадением" in page
    total = guests.queue(open_comp.pk).count()
    assert total > 0
    admin_client.post(reverse("athletes:guests_bulk"), {"action": "skip_all", "comp": open_comp.pk})
    assert guests.queue(open_comp.pk).count() == 0

    other = Athlete.objects.create(last_name="Сидоров", first_name="Олег", sex="M", birth_date=date(2004, 2, 2),
                                   region=region)
    guest = Athlete.objects.get(last_name="Сидоров", status=Athlete.Status.GUEST)
    guest.guest_skipped_at = None
    guest.save()
    linked, problems = guests.link_all([guest])
    assert linked == 1 and not problems
    assert EntryRow.objects.filter(athlete=other).exists()


def test_operator_enter_moves_to_next_athlete_hooks(open_comp, client):
    """Enter в вводе оператора (static/js/operator.js) ищет поле следующего спортсмена по этим классам:
    бег — .op-time-in по порядку, техника — .op-now-mark в карточке «Сейчас» (.q-now)."""
    open_start.import_rows(open_comp, open_start.read_table(text=TABLE))
    _login(client, open_comp, _operator(open_comp))
    run, lj = ev(open_comp, "run-100"), ev(open_comp, "long-jump")
    page = client.get(reverse("live:op_event", args=[open_comp.pk, run.pk])).content.decode()
    assert "js/operator.js" in page and page.count('class="field mono op-time-in"') == 3
    item = HeatEntry.objects.get(heat__event=lj)
    page = client.post(reverse("live:op_save_item", args=[open_comp.pk, lj.pk, item.pk]),
                       {f"m-{item.pk}-1": "7,10", f"status-{item.pk}": ""}).content.decode()
    # после сохранения попытки весь вид приходит заново, «Сейчас» с полем следующей попытки
    assert "op-card q-now" in page and f'id="m-{item.pk}-2"' in page and "op-now-mark" in page


def test_fast_enter_does_not_erase_neighbour(open_comp):
    """Enter → следующая дорожка: сохранения одного забега приходят одновременно. Запрос, начатый до того,
    как сосед сохранился, не должен стирать его время старым (пустым) значением."""
    from apps.live.services import operator_input

    open_start.import_rows(open_comp, open_start.read_table(text=TABLE))
    run = ev(open_comp, "run-100")
    stale = Heat.objects.prefetch_related("entries").get(event=run, number=1)
    first, second = stale.entries.order_by("position")
    assert len(list(stale.entries.all())) == 2                      # участники загружены до сохранения соседа
    operator_input.save_heat(run, Heat.objects.get(pk=stale.pk), {f"time-{first.pk}": "10,9"})
    operator_input.save_heat(run, stale, {f"time-{second.pk}": "11,2"})
    for item in (first, second):
        item.refresh_from_db()
    assert (first.result, second.result) == ("10.90", "11.20")
    assert (first.place, second.place) == (1, 2)


def test_record_and_season_best_frozen_for_the_day(open_comp, client):
    """Рекорд и СБ в шапке вида: снимок на 00:00 дня старта. Новое в базе за день не меняет его, а лучший результат
    на этих соревнованиях — меняет."""
    from apps.athletes.models import NationalRecord, SeasonBest
    from apps.athletes.services import records

    open_start.import_rows(open_comp, open_start.read_table(text=TABLE))
    run = ev(open_comp, "run-100")
    belarus = Region.objects.filter(kind=Region.Kind.OBLAST).first() or Region.objects.create(name="Брестская")
    other = Athlete.objects.create(last_name="Сезонов", first_name="Иван", sex="M", birth_date=date(2000, 1, 1),
                                   region=belarus)
    yesterday = timezone.localdate() - timedelta(days=1)
    SeasonBest.objects.create(athlete=other, discipline=run.discipline, result="10.80", date=yesterday)
    NationalRecord.objects.create(category="RB", sex="M", source_name="100 м", discipline=run.discipline,
                                  result="10.18")
    assert records.season_best_text(run) == "10.80 Сезонов Иван"
    # за день в базе появился результат лучше: шапка вида не меняется
    SeasonBest.objects.filter(athlete=other).update(result="10.60", value=D("10.60"))
    run = ev(open_comp, "run-100")
    assert records.season_best_text(run) == "10.80 Сезонов Иван"
    # а на этих соревнованиях пробежали быстрее — показываем это
    _login(client, open_comp, _operator(open_comp))
    heat = run.heats.get(number=1)
    item, guest = heat.entries.select_related("athlete").order_by("position")[:2]
    Athlete.objects.filter(pk=item.athlete_id).update(status="active", region=belarus)
    foreign = Region.objects.create(name="Россия", kind=Region.Kind.COUNTRY)
    # иностранец и участник без карточки СБ и рекорд не устанавливают, даже если быстрее
    client.post(reverse("live:op_save_heat", args=[open_comp.pk, run.pk, heat.pk]), {f"time-{guest.pk}": "10,05"})
    run = ev(open_comp, "run-100")
    assert records.season_best_text(run) == "10.80 Сезонов Иван"
    Athlete.objects.filter(pk=guest.athlete_id).update(status="active", region=foreign)
    run = ev(open_comp, "run-100")
    assert records.season_best_text(run) == "10.80 Сезонов Иван"
    assert records.shown_record_text(run).startswith("10.18")
    client.post(reverse("live:op_save_heat", args=[open_comp.pk, run.pk, heat.pk]), {f"time-{item.pk}": "10,70"})
    run = ev(open_comp, "run-100")
    assert records.season_best_text(run) == f"10.70 {item.athlete.full_name}"
    assert records.shown_record_text(run).startswith("10.18")
    client.post(reverse("live:op_save_heat", args=[open_comp.pk, run.pk, heat.pk]), {f"time-{item.pk}": "10,10"})
    run = ev(open_comp, "run-100")
    assert records.shown_record_text(run).startswith(f"10.10 {item.athlete.full_name}")


def test_operator_sees_place_in_heat_and_shared_lane_order_kept(open_comp, client):
    """На странице ввода место в забеге, а не общее по кругу; двое на одной дорожке не меняются местами."""
    open_start.import_rows(open_comp, open_start.read_table(text=TABLE))
    run = ev(open_comp, "run-100")
    _login(client, open_comp, _operator(open_comp))
    heat1, heat2 = run.heats.get(number=1), run.heats.get(number=2)
    items = {i.athlete.last_name: i for i in heat1.entries.select_related("athlete")}
    HeatEntry.objects.filter(pk=items["Иванов"].pk).update(position=4)     # двое на 4-й дорожке
    url = lambda h: reverse("live:op_save_heat", args=[open_comp.pk, run.pk, h.pk])  # noqa: E731
    client.post(url(heat2), {f"time-{heat2.entries.get().pk}": "10,00"})       # лучшее время круга в другом забеге
    first, second = sorted((items["Петров"], items["Иванов"]), key=lambda i: i.pk)
    for item, time in ((second, "10,70"), (first, "10,80")):
        page = client.post(url(heat1), {f"time-{item.pk}": time}).content.decode()
        assert page.index(first.athlete.last_name) < page.index(second.athlete.last_name)
    assert HeatEntry.objects.get(pk=second.pk).place == 2                    # общее место по кругу
    row = page[page.index(second.athlete.last_name):]
    assert '<span class="mono op-place">1 м.</span>' in row[:600]


def test_only_one_heat_is_live_and_header_names_it(open_comp, client):
    """Три забега с ручным вводом: «Идёт» только у забега после последнего с результатами, в шапке «Сейчас: Забег 3»."""
    run = ev(open_comp, "run-100")
    rows = ["Вид\tПол\tЗабег\tДорожка\tФамилия\tИмя"]
    for n in range(1, 7):
        rows.append(f"100 м\tМ\t{1 + (n - 1) // 2}\t{n}\tБегун{n}\tИван")
    open_start.import_rows(open_comp, open_start.read_table(text="\n".join(rows)))
    _login(client, open_comp, _operator(open_comp))
    for heat in run.heats.filter(number__in=(1, 2)):
        data = {f"time-{i.pk}": "11.00" for i in heat.entries.all()}
        client.post(reverse("live:op_save_heat", args=[open_comp.pk, run.pk, heat.pk]), data)
    view = board.event_view(run)
    assert [b["state"] for b in view["rounds"][0]["blocks"]] == ["unofficial", "unofficial", "live"]
    assert view["now"]["text"] == "Забег 3"
    page = client.get(reverse("lynx:online_event", args=[open_comp.pk, run.pk])).content.decode()
    assert page.count('class="st live"') == 1 and "Сейчас</span> <b>Забег 3</b>" in page
    # обновление страницы приносит и строку в шапке
    part = client.get(reverse("lynx:online_event", args=[open_comp.pk, run.pk]), HTTP_HX_REQUEST="true").content.decode()
    assert 'id="event-now" hx-swap-oob="true"' in part
    # все забеги с результатами: никто не «Идёт», строки «Сейчас» нет
    heat = run.heats.get(number=3)
    client.post(reverse("live:op_save_heat", args=[open_comp.pk, run.pk, heat.pk]),
                {f"time-{i.pk}": "11.00" for i in heat.entries.all()})
    view = board.event_view(run)
    assert "live" not in [b["state"] for b in view["rounds"][0]["blocks"]] and view["now"] is None


def test_header_shows_attempt_and_height(open_comp, client):
    names = "\n".join(f"Прыжок в длину М\tПрыгун{n}\tИван" for n in range(1, 3))
    open_start.import_rows(open_comp, open_start.read_table(text="Вид\tФамилия\tИмя\n" + names))
    lj = ev(open_comp, "long-jump")
    _login(client, open_comp, _operator(open_comp))
    a, b = HeatEntry.objects.filter(heat__event=lj).order_by("position")
    url = lambda e, i: reverse("live:op_save_item", args=[open_comp.pk, e.pk, i.pk])  # noqa: E731
    client.post(url(lj, a), {f"m-{a.pk}-1": "6.10"})
    assert board.event_view(lj)["now"]["text"] == "Попытка 1"
    client.post(url(lj, b), {f"m-{b.pk}-1": "X"})
    assert board.event_view(lj)["now"]["text"] == "Попытка 2"
    rows = "Вид\tПол\tФамилия\tИмя\n" + "\n".join(f"Прыжок в высоту\tЖ\tПрыгунья{n}\tАнна" for n in range(1, 3))
    open_start.import_rows(open_comp, open_start.read_table(text=rows))
    hj = ev(open_comp, "high-jump")
    hj.bar_heights = "1.40 1.45"
    hj.save()
    c, d = HeatEntry.objects.filter(heat__event=hj).order_by("position")
    client.post(url(hj, c), {"mark": "O", "height": "1.40"})
    assert board.event_view(hj)["now"]["text"] == "Высота 1.40"
    client.post(url(hj, d), {"mark": "O", "height": "1.40"})
    assert board.event_view(hj)["now"]["text"] == "Высота 1.45"


def test_manual_high_jump_ends_when_everyone_is_out(open_comp, client):
    rows = "Вид\tПол\tФамилия\tИмя\n" + "\n".join(f"Прыжок в высоту\tЖ\tПрыгунья{n}\tАнна" for n in range(1, 3))
    open_start.import_rows(open_comp, open_start.read_table(text=rows))
    hj = ev(open_comp, "high-jump")
    hj.bar_heights = "1.40 1.45"
    hj.save()
    _login(client, open_comp, _operator(open_comp))
    a, b = HeatEntry.objects.filter(heat__event=hj).order_by("position")
    url = lambda i: reverse("live:op_save_item", args=[open_comp.pk, hj.pk, i.pk])  # noqa: E731
    client.post(url(a), {"mark": "O", "height": "1.40"})
    client.post(url(b), {"mark": "O", "height": "1.40"})
    rnd = board.event_view(hj)["rounds"][0]
    assert rnd["status"] == "live" and rnd["blocks"][0]["state"] == "live"
    for i in (a, b):
        for _ in range(3):
            client.post(url(i), {"mark": "X", "height": "1.45"})
    view = board.event_view(hj)
    rnd = view["rounds"][0]
    # у всех три неудачи: «Идёт» сразу снимается, строки «Сейчас» нет
    assert rnd["status"] == "unofficial" and rnd["blocks"][0]["state"] == "unofficial" and view["now"] is None


def test_latest_results_by_last_input_not_by_schedule(open_comp, client):
    """Диск по расписанию раньше бега, но закончился позже: в «Последних результатах» он первым."""
    rows = "Вид\tПол\tЗабег\tДорожка\tФамилия\tИмя\n100 м\tМ\t1\t3\tБегун\tИван\nПрыжок в длину М\t\t\t\tПрыгун\tИван"
    open_start.import_rows(open_comp, open_start.read_table(text=rows))
    run, lj = ev(open_comp, "run-100"), ev(open_comp, "long-jump")
    lj.start_at = run.start_at - timedelta(hours=1)          # техника по расписанию раньше бега
    lj.save()
    _login(client, open_comp, _operator(open_comp))
    heat = run.heats.get()
    client.post(reverse("live:op_save_heat", args=[open_comp.pk, run.pk, heat.pk]),
                {f"time-{i.pk}": "11.00" for i in heat.entries.all()})
    item = HeatEntry.objects.get(heat__event=lj)
    client.post(reverse("live:op_save_item", args=[open_comp.pk, lj.pk, item.pk]), {f"m-{item.pk}-1": "6.10"})
    later = timezone.now() + timedelta(minutes=10)
    latest = board.latest(board.schedule(open_comp, now=later))
    assert [i["event"].pk for i in latest][:2] == [lj.pk, run.pk]


def test_latest_results_skip_rounds_without_places(open_comp, client):
    """Время круга вышло, а результатов нет: в «Последних результатах» его нет и нет заглушки (Дима 15.12.2026).
    Неофициальные места показываются сразу."""
    rows = "Вид\tПол\tЗабег\tДорожка\tФамилия\tИмя\n100 м\tМ\t1\t3\tБегун\tИван\nПрыжок в длину М\t\t\t\tПрыгун\tИван"
    open_start.import_rows(open_comp, open_start.read_table(text=rows))
    run, lj = ev(open_comp, "run-100"), ev(open_comp, "long-jump")
    _login(client, open_comp, _operator(open_comp))
    heat = run.heats.get()
    client.post(reverse("live:op_save_heat", args=[open_comp.pk, run.pk, heat.pk]),
                {f"time-{i.pk}": "11.00" for i in heat.entries.all()})
    later = timezone.now() + timedelta(hours=5)                 # прыжок по времени уже «Неофициально», но пуст
    latest = board.latest(board.schedule(open_comp, now=later))
    assert [i["event"].pk for i in latest] == [run.pk]
    assert latest[0]["leaders"][0]["result"].startswith("11.00")
    html = client.get(reverse("lynx:online", args=[open_comp.pk])).content.decode()
    assert "странице вида" not in html


def test_operator_screen_refresh_answers_204_until_this_event_changes(open_comp, client, monkeypatch):
    """Экран оператора обновляется по сигналу: если для его вида ничего нового, ответ 204 без сборки экрана."""
    from apps.live.services import pagecache
    from apps.lynx.services import push

    monkeypatch.setattr(pagecache.time, "time", lambda: 1_000_000.0)          # 15-секундное окно не меняется

    open_start.import_rows(open_comp, open_start.read_table(text=TABLE))
    run, jump = ev(open_comp, "run-100"), ev(open_comp, "long-jump")
    _login(client, open_comp, _operator(open_comp, run))
    url = reverse("live:op_event", args=[open_comp.pk, run.pk])
    tag = client.get(url, HTTP_HX_REQUEST="true")["X-Online-Tag"]
    assert client.get(url, HTTP_HX_REQUEST="true", HTTP_X_ONLINE_HAVE=tag).status_code == 204
    push.notify(open_comp.pk, {"t": "tables"}, event_id=jump.pk)              # ввели в другом виде
    assert client.get(url, HTTP_HX_REQUEST="true", HTTP_X_ONLINE_HAVE=tag).status_code == 204
    heat = run.heats.get(number=1)
    item = heat.entries.first()
    client.post(reverse("live:op_save_heat", args=[open_comp.pk, run.pk, heat.pk]), {f"time-{item.pk}": "10,9"})
    assert client.get(url, HTTP_HX_REQUEST="true", HTTP_X_ONLINE_HAVE=tag).status_code == 200


def test_chief_operator_issues_pins_and_sees_all_events(open_comp, client, admin_client):
    run, lj = ev(open_comp, "run-100"), ev(open_comp, "long-jump")
    admin_client.post(reverse("live:operators", args=[open_comp.pk]),
                      {"name": "Главный", "chief": "1", "events": [run.pk]})
    chief = Operator.objects.get(name="Главный")
    assert chief.chief and not chief.events.exists()
    assert set(chief.allowed_events()) == set(open_comp.events.all())

    pins = reverse("live:op_pins", args=[open_comp.pk])
    assert client.get(pins).status_code == 302                           # без PIN не пускает
    _login(client, open_comp, chief)
    home = client.get(reverse("live:op_home", args=[open_comp.pk])).content.decode()
    assert "PIN операторов" in home and "100 м" in home and "Прыжок в длину" in home
    assert client.get(reverse("live:op_event", args=[open_comp.pk, run.pk])).status_code == 200

    # создаёт оператора на сектор; сделать главного не может
    client.post(pins, {"name": "Сектор длины", "chief": "1", "events": [lj.pk]})
    op = Operator.objects.get(name="Сектор длины")
    assert not op.chief and list(op.events.all()) == [lj]
    page = client.get(pins).content.decode()
    assert op.pin in page and chief.pin in page

    action = reverse("live:op_pin_action", args=[open_comp.pk, op.pk])
    client.post(action, {"action": "toggle"})
    op.refresh_from_db()
    assert not op.active
    old = op.pin
    client.post(action, {"action": "new_pin"})
    op.refresh_from_db()
    assert op.pin != old

    # других главных и себя меняет только секретарь
    other = Operator.objects.create(competition=open_comp, name="Второй", chief=True, pin=Operator.new_pin(open_comp))
    assert other.pin not in client.get(pins).content.decode()
    for target in (other, chief):
        resp = client.post(reverse("live:op_pin_action", args=[open_comp.pk, target.pk]), {"action": "delete"})
        assert resp.status_code == 404
    client.post(action, {"action": "delete"})
    assert not Operator.objects.filter(pk=op.pk).exists()


def test_plain_operator_has_no_pin_page(open_comp, client, admin_client):
    op = _operator(open_comp)
    _login(client, open_comp, op)
    pins = reverse("live:op_pins", args=[open_comp.pk])
    assert client.get(pins).status_code == 302
    client.post(pins, {"name": "Чужой"})
    assert not Operator.objects.filter(name="Чужой").exists()
    resp = client.post(reverse("live:op_pin_action", args=[open_comp.pk, op.pk]), {"action": "delete"})
    assert resp.status_code == 302 and Operator.objects.filter(pk=op.pk).exists()
    assert "PIN операторов" not in client.get(reverse("live:op_home", args=[open_comp.pk])).content.decode()
    assert admin_client.get(pins).status_code == 302                     # секретарь — на свою страницу


def test_pin_bruteforce_from_many_addresses_is_stopped(open_comp, client, monkeypatch):
    """Подбор с разных адресов: общий счётчик на соревнование закрывает вход по PIN и шлёт тревогу."""
    from django.core.cache import cache

    from apps.analytics import health
    from apps.live import operator_views

    cache.clear()
    sent = []
    monkeypatch.setattr(health, "send", lambda text: sent.append(text) or True)
    op = _operator(open_comp)
    login = reverse("live:op_login", args=[open_comp.pk])
    wrong = "999999" if op.pin != "999999" else "888888"
    for n in range(operator_views.PIN_TRIES_ALL):
        client.post(login, {"pin": wrong}, HTTP_X_FORWARDED_FOR=f"10.0.{n // 200}.{n % 200}")
    page = client.post(login, {"pin": op.pin}, HTTP_X_FORWARDED_FOR="10.9.9.9").content.decode()
    assert "временно закрыт" in page and len(sent) == 1
    cache.clear()


def test_manual_input_wins_over_fieldlynx(open_comp, client):
    """Рождественские старты 21.12: по шесту шёл и FieldLynx, онлайн показывал его попытки и вызов, а не ввод."""
    from apps.lynx.models import LiveAttempt, LiveState
    from apps.lynx.views import _now_blocks

    rows = "Вид\tПол\tФамилия\tИмя\n" + "\n".join(f"Прыжок в высоту\tЖ\tПрыгунья{n}\tАнна" for n in range(1, 4))
    open_start.import_rows(open_comp, open_start.read_table(text=rows))
    hj = ev(open_comp, "high-jump")
    hj.bar_heights = "1.40 1.45"
    hj.lynx_number = 7
    hj.save()
    a, b, c = HeatEntry.objects.filter(heat__event=hj).order_by("position")
    for i, n in zip((a, b, c), (1, 2, 3)):
        i.entry_row.bib = n
        i.entry_row.save()
    # FieldLynx: у третьей XO на 1.40, она вызвана
    LiveAttempt.objects.create(competition=open_comp, event_no=7, bib=3, height=D("1.40"), cell="XO")
    LiveState.objects.create(competition=open_comp, notebook=1, event_no=7, bib=3, name="Анна Прыгунья3",
                             called_at=timezone.now())
    _login(client, open_comp, _operator(open_comp))
    url = lambda i: reverse("live:op_save_item", args=[open_comp.pk, hj.pk, i.pk])  # noqa: E731
    client.post(url(a), {"mark": "X", "height": "1.40"})
    client.post(url(c), {"mark": "-", "height": "1.40"})
    block = board.event_view(hj)["rounds"][0]["blocks"][0]
    cells = {r["name"]: r["cells"] for r in block["rows"]}
    states = {r["name"]: r["state"] for r in block["rows"]}
    assert cells["Прыгунья3 Анна"] == {"1.40": "-"} and cells["Прыгунья1 Анна"] == {"1.40": "X"}
    assert states["Прыгунья2 Анна"] == "now" and states["Прыгунья1 Анна"] == "next"
    [card] = _now_blocks(open_comp)
    assert card["state"].bib == 2 and card["next_bib"] == 1 and card["result"] == "1.40"
    # ввод давно не шёл: вызов FieldLynx всё равно не показываем, вид ведут вводом
    LiveAttempt.objects.filter(event_no=7).update(updated_at=timezone.now() - timedelta(minutes=20))
    HeatEntry.objects.filter(heat__event=hj).update(updated_at=timezone.now() - timedelta(minutes=10))
    assert _now_blocks(open_comp) == []
    # дальше пошёл FieldLynx (попытка новее ввода): онлайн снова по FieldLynx
    LiveAttempt.objects.create(competition=open_comp, event_no=7, bib=2, height=D("1.40"), cell="O")
    cells = {r["name"]: r["cells"] for r in board.event_view(hj)["rounds"][0]["blocks"][0]["rows"]}
    assert cells["Прыгунья3 Анна"] == {"1.40": "XO"} and cells["Прыгунья2 Анна"] == {"1.40": "O"}

def test_out_of_competition_no_place_and_last(open_comp, client):
    """Дима 21.12.2026: вне конкурса (в/к) места не получает, в протоколе идёт последним с пометкой «в/к»."""
    from apps.protocols.services import result_doc, results_apply

    rows = "Вид\tПол\tФамилия\tИмя\n" + "\n".join(f"Прыжок в длину\tМ\t{n}\tПётр" for n in ("Первый", "Второй", "Третий"))
    open_start.import_rows(open_comp, open_start.read_table(text=rows))
    lj = ev(open_comp, "long-jump")
    a, b, c = HeatEntry.objects.filter(heat__event=lj).select_related("entry_row").order_by("position")
    for item, mark in ((a, "6.50"), (b, "7.20"), (c, "6.80")):
        item.attempts = [{"m": mark, "w": "+0.5"}]
        item.save()
    b.entry_row.participation = EntryRow.Participation.OUT_OF_COMPETITION     # лучший результат, но в/к
    b.entry_row.save()
    results_apply.recompute_event(lj)
    items = list(HeatEntry.objects.filter(heat__event=lj).select_related("entry_row", "heat__event__discipline"))
    places = {i.athlete.last_name: i.place for i in items}
    assert places == {"Третий": 1, "Первый": 2, "Второй": None}
    ordered = sorted(items, key=result_doc.order_key)
    assert [i.athlete.last_name for i in ordered] == ["Третий", "Первый", "Второй"]
    assert [result_doc.place_text(i) for i in ordered] == [1, 2, "в/к"]


def test_out_of_competition_order_among_themselves_track():
    from types import SimpleNamespace

    from apps.protocols.services import result_doc

    class Row(SimpleNamespace):
        Participation = EntryRow.Participation

        def scoring_part(self):
            return self.part

    run = SimpleNamespace(event=SimpleNamespace(discipline=SimpleNamespace(group="run")))
    vk, k = Row(part="vk"), Row(part="k")
    items = [SimpleNamespace(place=None, status="", result="7.40", result_value=D("7.40"), entry_row=vk, heat=run,
                             position=1),
             SimpleNamespace(place=None, status="DNF", result="DNF", result_value=None, entry_row=k, heat=run, position=2),
             SimpleNamespace(place=None, status="", result="7.20", result_value=D("7.20"), entry_row=vk, heat=run,
                             position=3),
             SimpleNamespace(place=1, status="", result="7.30", result_value=D("7.30"), entry_row=k, heat=run, position=4)]
    assert [i.result for i in sorted(items, key=result_doc.order_key)] == ["7.30", "7.20", "7.40", "DNF"]
