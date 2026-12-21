"""Приём потока FieldLynx в базу: попытки, текущий спортсмен, таймер, пропуски, перенос секретарём в протокол."""

from datetime import timedelta
from decimal import Decimal as D
from pathlib import Path

from django.urls import reverse
from django.utils import timezone

from apps.competitions.models import CompetitionEvent, Discipline
from apps.lynx.models import LiveAttempt, LiveState
from apps.lynx.services import ingest
from apps.protocols.models import HeatEntry
from tests.test_start_lists import comp  # noqa: F401

FIX = Path(__file__).parent / "fixtures/lynx"


def _feed(router, port, name, chunk=777):
    data = (FIX / name).read_bytes()
    for i in range(0, len(data), chunk):
        router.feed(port, "10.0.0.1:1", data[i:i + chunk])


def _setup(comp):
    """Соревнование в эфире: прыжок в длину получает номер Lynx 15, прыжок в высоту 13, как в записи.
    Эфир действует только в даты соревнования (±1 день), поэтому даты — сегодня."""
    comp.lynx_live = comp.lynx_ports = True                 # старые порты: в тестах путь через Router
    comp.start_date = timezone.localdate() - timedelta(days=1)
    comp.end_date = timezone.localdate() + timedelta(days=1)
    comp.save()
    lj = comp.events.get(discipline__code="long-jump")
    lj.lynx_number = 15
    lj.save()
    hj = CompetitionEvent.objects.create(competition=comp, discipline=Discipline.objects.get(code="high-jump"),
                                         age_group=lj.age_group, sex="F", lynx_number=13)
    return lj, hj


def test_nothing_is_saved_when_no_competition_is_live(db, comp):
    _feed(ingest.Router(), 2001, "fieldlynx_stream_field_events.bin")
    assert LiveAttempt.objects.count() == 0 and LiveState.objects.count() == 0


def test_long_jump_attempts_wind_and_current_athlete(db, comp):
    lj, hj = _setup(comp)
    _feed(ingest.Router(), 2001, "fieldlynx_stream_field_events.bin")
    graves = {a.attempt: a for a in LiveAttempt.objects.filter(event_no=15, bib=121)}
    assert graves[1].mark == D("11.11") and graves[1].wind == D("1.3")        # ветер пришёл вторым пакетом
    assert graves[2].mark is None and graves[2].kind == "X" and graves[2].wind == D("2.4")
    assert graves[3].mark == D("6.33") and graves[4].mark == D("12.36")
    assert LiveAttempt.objects.filter(event_no=15, bib=154, kind="-").exists()   # пропуск
    assert LiveAttempt.objects.get(event_no=15, bib=121, attempt=1).event_id == lj.pk
    state = LiveState.objects.get(notebook=1)
    assert state.event_no == 13 and state.name == "Nakeitra Jones"                # последний пакет записи: высота


def test_high_jump_cells_per_height(db, comp):
    _setup(comp)
    _feed(ingest.Router(), 2001, "fieldlynx_stream_field_events.bin")
    cells = {a.height: a.cell for a in LiveAttempt.objects.filter(event_no=13, bib=171)}
    assert cells[D("2.15")] == "XXO" and cells[D("2.20")] == "---" and cells[D("2.10")] == "XO"
    assert cells[D("2.35")] == "O" and D("2.25") not in {h for h, c in cells.items() if not c}
    best = {r["name"]: r["best_height"] for r in ingest.event_live_rows(comp, 13)}
    assert best["Nakeitra Jones"] == D("2.40") and best["Adriane Sims"] == D("2.45") and best["Amy Acuff"] is None
    rows = ingest.event_live_rows(comp, 13)
    assert rows[0]["name"] == "Adriane Sims" and rows[0]["place"] == 1 and rows[1]["place"] == 2


def test_timer_from_board_port_sets_seconds(db, comp):
    _setup(comp)
    router = ingest.Router()
    _feed(router, 2001, "fieldlynx_stream_long_jump.bin")                         # кто на секторе
    _feed(router, 2021, "fieldlynx_board_attempt_timer.bin")
    state = LiveState.objects.get(notebook=1)
    assert state.timer_seconds == 0 and state.timer_at is not None and state.name


def test_missing_attempts_are_detected():
    assert ingest.missing_attempts([1, 2, 4]) == [3]
    assert ingest.missing_attempts([]) == [] and ingest.missing_attempts([1, 2, 3]) == []


def test_online_page_is_public_and_shows_missing(db, client, comp):
    _setup(comp)
    LiveAttempt.objects.create(competition=comp, event_no=15, bib=7, name="Тестов Тест", attempt=1, mark=D("7.10"))
    LiveAttempt.objects.create(competition=comp, event_no=15, bib=7, name="Тестов Тест", attempt=3, mark=D("7.30"))
    comp.published = True
    comp.save()
    page = client.get(reverse("lynx:online_event", args=[comp.pk, comp.events.get(lynx_number=15).pk])).content.decode()
    assert "Тестов Тест" in page and "7.30" in page and "нет" in page and "Идёт" in page
    assert "Принять в протокол" not in page                                      # кнопка только секретарю


def test_secretary_approves_event_into_protocol(db, admin_client, comp):
    lj, hj = _setup(comp)
    admin_client.post(reverse("protocols:build", args=[comp.pk]))
    items = list(HeatEntry.objects.filter(heat__event=lj).select_related("entry_row"))
    assert len(items) >= 2
    a, b = items[0], items[1]
    for item, bib in ((a, 501), (b, 502)):
        item.entry_row.bib = bib
        item.entry_row.save()
    for bib, attempt, mark in ((501, 1, "7.10"), (501, 2, "7.40"), (502, 1, "7.25")):
        LiveAttempt.objects.create(competition=comp, event=lj, event_no=15, bib=bib, name="x", attempt=attempt,
                                   mark=D(mark), wind=D("0.5"))
    LiveAttempt.objects.create(competition=comp, event=lj, event_no=15, bib=999, name="чужой", attempt=1, mark=D("9"))
    LiveAttempt.objects.create(competition=comp, event=lj, event_no=15, bib=502, name="x", attempt=2, kind="X")
    comp.season = "outdoor"                                                      # на стадионе ветер сохраняется
    comp.save()
    page = admin_client.get(reverse("protocols:results", args=[lj.pk])).content.decode()
    assert "неутверждённых попыток" in page
    resp = admin_client.post(reverse("lynx:approve", args=[lj.pk]), follow=True).content.decode()
    assert "Принято из Lynx" in resp and "999" in resp
    a.refresh_from_db()
    b.refresh_from_db()
    assert a.result == "7.40" and a.place == 1 and b.result == "7.25" and b.place == 2
    assert a.attempts[0] == {"m": "7.10", "w": "+0.5"} and b.attempts[1]["m"] == "X"
    assert not LiveAttempt.objects.filter(bib__in=(501, 502), approved_at__isnull=True).exists()
    assert LiveAttempt.objects.get(bib=999).approved_at is None                  # нераспознанный остаётся


def test_two_competitions_live_at_the_same_time_use_their_own_port_groups(db, comp):
    """Один номер вида 15 у двух соревнований: данные идут по группе портов, не смешиваются."""
    from apps.competitions.models import AgeGroup, Competition
    from apps.lynx.services import ports

    _setup(comp)                                                                  # группа 0: порты 2001...
    today = timezone.localdate()
    other = Competition.objects.create(name="Второе", city="Гомель", start_date=today,
                                       end_date=today, entries_deadline="2027-01-10T00:00:00Z",
                                       lynx_live=True, lynx_ports=True, lynx_group=1)
    sen = AgeGroup.objects.create(competition=other, category="SEN", birth_year_to=2007)
    CompetitionEvent.objects.create(competition=other, discipline=Discipline.objects.get(code="long-jump"),
                                    age_group=sen, sex="F", lynx_number=15)
    router = ingest.Router()
    _feed(router, 2001, "fieldlynx_stream_long_jump.bin")
    _feed(router, 2101, "fieldlynx_stream_long_jump.bin", chunk=500)
    assert ports.port_info(2101) == (1, "field", 1) and ports.port_info(2221) == (2, "field_board", 1)
    assert ports.port_info(2011) == (0, "finish", 0) and ports.port_info(1999) is None
    first = LiveAttempt.objects.filter(competition=comp)
    second = LiveAttempt.objects.filter(competition=other)
    assert first.count() == second.count() > 0
    assert set(first.values_list("event_id", flat=True)) != set(second.values_list("event_id", flat=True))


def test_competition_form_blocks_second_live_in_same_group(db, admin_client, comp):
    from apps.competitions.models import Competition

    comp.lynx_live = comp.lynx_ports = True
    comp.save()
    other = Competition.objects.create(name="Другое", city="Минск", start_date=comp.start_date,
                                       end_date=comp.end_date, entries_deadline=comp.entries_deadline)
    data = {"name": other.name, "level": "cup", "season": "indoor", "city": "Минск", "start_date": "2027-01-14",
            "end_date": "2027-01-16", "entries_deadline": "2027-01-12T18:00", "published": "on", "team_limit": 3,
            "max_team_disciplines": 2, "max_team_relays": 1, "affiliation_mode": "region", "lynx_live": "on",
            "lynx_group": 0}
    page = admin_client.post(reverse("competitions:manage_edit", args=[other.pk]), data).content.decode()
    other.refresh_from_db()
    assert not other.lynx_live and "уже в эфире" in page
    data["lynx_group"] = 1
    admin_client.post(reverse("competitions:manage_edit", args=[other.pk]), data)
    other.refresh_from_db()
    assert other.lynx_live and other.lynx_group == 1


def test_now_and_next_are_marked_by_start_order(db, client, comp):
    lj, _ = _setup(comp)
    client.get("/")  # прогрев
    from django.test import Client

    from apps.protocols.services import start_lists

    start_lists.build_start(comp, seed=1)
    items = list(HeatEntry.objects.filter(heat__event=lj).select_related("entry_row").order_by("heat__number", "position"))
    for n, item in enumerate(items, start=601):
        item.entry_row.bib = n
        item.entry_row.save()
    bibs = [i.entry_row.bib for i in items]
    assert len(bibs) >= 3
    state_row = LiveState.objects.create(competition=comp, notebook=1, event_no=15, bib=bibs[1], name="Второй",
                                         attempt=1, called_at=timezone.now())
    LiveAttempt.objects.create(competition=comp, event=lj, event_no=15, bib=bibs[0], name="Первый", attempt=1, mark=D("5.00"))
    LiveAttempt.objects.update(updated_at=timezone.now() - timedelta(seconds=10))   # 5 секунд показа прошли
    rows = ingest.event_live_rows(comp, 15, bibs[1])
    state = {r["bib"]: r["state"] for r in rows}
    assert state[bibs[1]] == "now" and state[bibs[2]] == "next" and state[bibs[0]] == ""
    assert len(rows) == len(bibs)                                                  # все из стартового протокола
    assert ingest.next_bib([1, 2, 3], 3) == 1 and ingest.next_bib([1, 2, 3], 1, skip={2}) == 3
    assert ingest.next_bib([1, 2, 3], 9) is None
    comp.published = True
    comp.save()
    hub = Client().get(reverse("lynx:online", args=[comp.pk])).content.decode()
    assert "/ws/online/" in hub and "<script" not in hub.split("</title>")[0].split("<title>")[1]
    page = Client().get(reverse("lynx:online_event", args=[comp.pk, lj.pk])).content.decode()
    assert "в секторе" in page and "следом" in page and "live-row-now" in page and "Следом:" in page
    assert "/ws/online/" in page
    assert "Второй" in hub and "ol-card" in hub                            # вызванный спортсмен на плашке вида
    state_row.timer_seconds, state_row.timer_at = 45, timezone.now()
    state_row.save()
    assert "live-timer" in Client().get(reverse("lynx:online", args=[comp.pk])).content.decode()
    LiveAttempt.objects.create(competition=comp, event=lj, event_no=15, bib=bibs[1], name="Второй", attempt=1,
                               mark=D("6.42"), wind=D("1.1"))
    hub = Client().get(reverse("lynx:online", args=[comp.pk])).content.decode()
    assert "6.42 (+1.1)" in hub and 'data-notebook="1"' not in hub         # пришёл результат: таймер выключен
    state_row.bib, state_row.name, state_row.called_at = bibs[2], "Третий", timezone.now()
    state_row.timer_seconds, state_row.timer_at = 60, timezone.now()
    state_row.save()                                                      # вызвали следующего сразу после попытки
    hub = Client().get(reverse("lynx:online", args=[comp.pk])).content.decode()
    assert "6.42 (+1.1)" in hub and "data-refresh-in" in hub and 'data-notebook="1"' not in hub
    LiveAttempt.objects.filter(event_no=15).update(updated_at=timezone.now() - timedelta(seconds=6))
    hub = Client().get(reverse("lynx:online", args=[comp.pk])).content.decode()
    assert "6.42" not in hub and 'data-notebook="1"' in hub              # через 5 секунд уже следующий с таймером
    state_row.bib, state_row.name = bibs[1], "Второй"
    state_row.called_at = state_row.timer_at = timezone.now() - timedelta(minutes=6)   # 5 минут тишины: убираем
    state_row.save()
    assert "Второй" not in Client().get(reverse("lynx:online", args=[comp.pk])).content.decode()
    state_row.called_at, state_row.bib, state_row.name = timezone.now(), 99999, "Clare Look-Jaeger"
    state_row.save()                                                      # тестовый спортсмен не из стартового списка
    assert "Clare" not in Client().get(reverse("lynx:online", args=[comp.pk])).content.decode()


def test_websocket_pushes_updates_to_online_page(db):
    """Данные приёмника доходят до браузера по WebSocket сразу, без опроса."""
    import asyncio

    from channels.testing import WebsocketCommunicator

    from apps.lynx.services import push
    from config.asgi import application

    async def scenario():
        comm = WebsocketCommunicator(application, "/ws/online/7/")
        comm.scope["headers"] = [(b"origin", b"http://testserver"), (b"host", b"testserver")]
        connected, _ = await comm.connect()
        assert connected
        await asyncio.to_thread(push.notify, 7, {"t": "timer", "n": 1, "s": 42})
        await asyncio.to_thread(push.notify, 8, {"t": "now"})                  # чужое соревнование не приходит
        assert await comm.receive_json_from() == {"t": "timer", "n": 1, "s": 42}
        assert await comm.receive_nothing(timeout=0.2)
        await comm.disconnect()

    asyncio.run(scenario())


def test_live_high_jump_places_by_failures(db, comp):
    def cell(bib, text):
        LiveAttempt.objects.create(competition=comp, event_no=55, bib=bib, name=str(bib), height=D("1.40"), cell=text)

    cell(72, "X0")
    cell(110, "0")
    cell(245, "O")
    cell(182, "XXO")
    cell(132, "X")
    places = {r["bib"]: r["place"] for r in ingest.event_live_rows(comp, 55)}
    assert places == {110: 1, 245: 1, 72: 3, 182: 4, 132: None}
    assert [r["bib"] for r in ingest.event_live_rows(comp, 55)][:4] in ([110, 245, 72, 182], [245, 110, 72, 182])


def test_live_long_jump_tie_by_next_best(db, comp):
    for bib, marks in ((1, ["6.10", "5.90"]), (2, ["6.10", "6.00"]), (3, ["6.20"])):
        for n, m in enumerate(marks, 1):
            LiveAttempt.objects.create(competition=comp, event_no=56, bib=bib, name=str(bib), attempt=n, mark=D(m))
    rows = ingest.event_live_rows(comp, 56)
    assert [(r["bib"], r["place"]) for r in rows] == [(3, 1), (2, 2), (1, 3)]


def test_absent_athletes_are_skipped_for_next():
    order = [57, 270, 72, 110, 245, 182, 13, 122]
    have = {57, 270, 72, 110, 245, 182}
    assert ingest.absent_bibs(order, have, 182) == set()                       # первый круг: 13 ещё может выйти
    assert ingest.absent_bibs(order, have - {270}, 182) == {270}                # 270 пропустили: неявка
    assert ingest.absent_bibs(order, have, 57) == {13, 122}                     # пошёл новый круг: пустые не выйдут
    assert ingest.next_bib(order, 182, skip=ingest.absent_bibs(order, have, 57)) == 57


def test_passed_heights_before_first_are_dashes(db, comp):
    from apps.live.services.board import _live_field_rows

    event = comp.events.first()
    event.lynx_number = 57
    for bib, h, c in ((1, "1.40", "O"), (1, "1.70", "XO"), (2, "1.70", "O")):
        LiveAttempt.objects.create(competition=comp, event_no=57, bib=bib, name=str(bib), height=D(h), cell=c)
    rows = {r["bib"]: r for r in _live_field_rows(event, [], None)}
    assert rows[2]["cells"]["1.40"] == "-" and rows[1]["cells"]["1.40"] == "O"


def test_live_out_of_competition_gets_no_place(db, comp):
    """Дима 21.12.2026: в/к в онлайне без места, даже если прыгнул лучше всех; в конце списка."""
    from datetime import date

    from django.utils import timezone

    from apps.competitions.models import AgeGroup
    from apps.entries.models import Entry, EntryRow
    from apps.athletes.models import Athlete

    def cell(bib, text):
        LiveAttempt.objects.create(competition=comp, event_no=55, bib=bib, name=str(bib), height=D("1.40"), cell=text)

    cell(72, "X0")
    cell(110, "0")
    cell(245, "O")
    cell(182, "XXO")
    ev = CompetitionEvent.objects.create(competition=comp, discipline=Discipline.objects.get(code="high-jump"),
                                         age_group=AgeGroup.objects.filter(competition=comp).first(), sex="M",
                                         start_at=timezone.now(), lynx_number=55)
    from apps.accounts.models import Region

    athlete = Athlete.objects.create(last_name="Вкэтот", first_name="Иван", sex="M", birth_date=date(2000, 1, 1),
                                     region=Region.objects.get(name="Витебская"))
    EntryRow.objects.create(status="pending", entry=Entry.objects.filter(competition=comp).first(), athlete=athlete,
                            event=ev, participation="vk", bib=245)
    places = {r["bib"]: r["place"] for r in ingest.event_live_rows(comp, 55)}
    assert places[245] is None
    assert places[110] == 1
    assert [r["bib"] for r in ingest.event_live_rows(comp, 55)][-1] == 245
    assert {r["bib"]: r["vk"] for r in ingest.event_live_rows(comp, 55)}[245] is True
