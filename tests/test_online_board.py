"""Онлайн-результаты: расписание со статусами кругов, страница вида (стартовый список, Lynx, утверждённые
результаты с Q/q), правило «неутверждённое публике не видно»."""

from datetime import date, timedelta
from decimal import Decimal as D

from django.urls import reverse
from django.utils import timezone

from apps.athletes.models import PersonalBest
from apps.live.services import board
from apps.lynx.models import LiveAttempt, LiveRun
from apps.lynx.services import ingest
from apps.protocols.models import Heat, HeatEntry
from apps.protocols.services import results_apply
from tests.test_start_lists import comp  # noqa: F401


def _statuses(comp, now=None):
    days = board.schedule(comp, now=now)
    return {(i["event"].discipline.code, i["round"]): i["status"] for items in days.values() for i in items}


def test_statuses_go_from_soon_to_official(db, admin_client, comp):
    assert set(_statuses(comp).values()) == {"soon"}                       # старта нет
    admin_client.post(reverse("protocols:build", args=[comp.pk]))
    assert set(_statuses(comp).values()) == {"soon"}                       # сформирован, но не опубликован
    comp.start_published_at = timezone.now()
    comp.save()
    assert _statuses(comp)[("run-60", 1)] == "start"
    run60 = comp.events.get(discipline__code="run-60")
    run60.lynx_number = 9
    run60.save()
    LiveRun.objects.create(competition=comp, event=run60, event_no=9, round=1, heat=1, finished=False, rows=[])
    ingest.note_clock(comp, "4.7")                                         # на табло бежит время
    assert _statuses(comp)[("run-60", 1)] == "live"                        # забег бежит
    LiveRun.objects.filter(heat=1).update(finished=True)
    assert _statuses(comp)[("run-60", 1)] == "live"                        # второй забег впереди
    LiveRun.objects.create(competition=comp, event=run60, event_no=9, round=1, heat=2, finished=True, rows=[])
    assert _statuses(comp)[("run-60", 1)] == "live"                        # финиш последнего забега висит 30 секунд
    assert _statuses(comp, now=timezone.now() + timedelta(seconds=31))[("run-60", 1)] == "unofficial"
    run60.results_official_at = timezone.now()
    run60.save()
    assert _statuses(comp)[("run-60", 1)] == "official"


def test_field_event_is_live_while_attempts_arrive(db, admin_client, comp):
    admin_client.post(reverse("protocols:build", args=[comp.pk]))
    lj = comp.events.get(discipline__code="long-jump")
    lj.lynx_number = 15
    lj.save()
    LiveAttempt.objects.create(competition=comp, event=lj, event_no=15, round=1, bib=1, attempt=1, mark=D("7.00"))
    assert _statuses(comp)[("long-jump", 3)] == "live"                     # один круг: круг Lynx не важен
    later = timezone.now() + timedelta(minutes=6)                          # 5 минут без попыток
    assert _statuses(comp, now=later)[("long-jump", 3)] == "unofficial"


def test_event_page_start_list_then_unconfirmed_hidden_then_official(db, admin_client, client, comp):
    admin_client.post(reverse("protocols:build", args=[comp.pk]))
    comp.published = True
    comp.start_published_at = timezone.now()
    comp.save()
    event = comp.events.get(discipline__code="run-60")
    first = HeatEntry.objects.filter(heat__event=event, heat__number=1).select_related("athlete").first()
    PersonalBest.objects.create(athlete=first.athlete, discipline=event.discipline, result="6.91", date=date(2025, 2, 1))
    url = reverse("lynx:online_event", args=[comp.pk, event.pk])
    page = client.get(url).content.decode()
    assert first.athlete.full_name in page and "6.91" in page and "Стартовый список" in page
    assert "<th>Результат</th>" not in page                               # до результатов колонки нет
    first.result_value = D("7.05")
    first.save()
    results_apply.recompute_event(event)
    assert "7.05" not in client.get(url).content.decode()                  # секретарь ввёл, но не утвердил
    admin_client.post(reverse("protocols:confirm", args=[event.pk]))
    page = client.get(url).content.decode()
    assert "7.05" in page and "Официально" in page
    hub = client.get(reverse("lynx:online", args=[comp.pk])).content.decode()
    assert "Последние результаты" in hub and "7.05" in hub and "st official" in hub


def test_qualifiers_are_marked_after_rounds(db, admin_client, client, comp):
    admin_client.post(reverse("protocols:build", args=[comp.pk]))
    comp.published = True
    comp.save()
    event = comp.events.get(discipline__code="run-60")
    admin_client.post(reverse("protocols:toggle_rounds", args=[event.pk]))
    admin_client.post(reverse("protocols:set_advance", args=[event.pk]), {"mode": "final", "final-place": 2, "final-time": 2})
    for n, item in enumerate(HeatEntry.objects.filter(heat__event=event).order_by("heat__number", "position")):
        item.result_value = D("7") + D(n) / 10
        item.save()
    results_apply.recompute_event(event)
    admin_client.post(reverse("protocols:confirm", args=[event.pk]))
    event.refresh_from_db()
    assert event.heats.filter(round=Heat.Round.FINAL).exists()
    marks = board.qualifiers(event, Heat.Round.HEATS)
    final_rows = set(HeatEntry.objects.filter(heat__event=event, heat__round=Heat.Round.FINAL)
                     .values_list("entry_row_id", flat=True))
    assert set(marks) == final_rows and "Q" in marks.values() and "q" in marks.values()
    places = {i.entry_row_id: i.place for i in HeatEntry.objects.filter(heat__event=event, heat__round=Heat.Round.HEATS)}
    assert all((places[row] <= 2) == (mark == "Q") for row, mark in marks.items())
    view = board.event_view(event)
    heats_round = next(r for r in view["rounds"] if r["round"] == Heat.Round.HEATS)
    final_round = next(r for r in view["rounds"] if r["round"] == Heat.Round.FINAL)
    assert heats_round["status"] == "official" and final_round["status"] != "official"
    page = client.get(reverse("lynx:online_event", args=[comp.pk, event.pk]) + "?round=1").content.decode()
    assert 'qual-tag">Q<' in page and 'qual-tag">q<' in page
    # по умолчанию открыт последний круг с данными, вкладки кругов со статусами
    page = client.get(reverse("lynx:online_event", args=[comp.pk, event.pk])).content.decode()
    assert "Предварительные забеги" in page and "Финал" in page


def test_hub_rows_carry_filters_and_live_tab_only_while_online_is_active(db, admin_client, client, comp):
    admin_client.post(reverse("protocols:build", args=[comp.pk]))
    comp.published = True
    comp.save()
    detail = reverse("competitions:detail", args=[comp.pk])
    assert reverse("lynx:online", args=[comp.pk]) not in client.get(detail).content.decode()
    comp.start_published_at = timezone.now()
    comp.save()
    assert "tab-live" not in client.get(detail).content.decode()         # старт опубликован, но соревнование не сегодня
    assert "nav-live" not in client.get("/").content.decode()
    comp.start_date = timezone.localdate()
    comp.end_date = timezone.localdate() + timedelta(days=1)
    comp.save()
    page = client.get(detail).content.decode()
    assert "tab-live" in page and page.index("tab-live") < page.index("?tab=info")   # первой вкладкой
    comp.start_date, comp.end_date = date(2027, 1, 14), date(2027, 1, 16)
    comp.lynx_live = True                                                 # «в эфире» включает онлайн в любой день
    comp.save()
    assert "tab-live" in client.get(detail).content.decode()
    assert "nav-live" not in client.get("/").content.decode()            # в шапке сайта «Онлайна» больше нет
    hub = client.get(reverse("lynx:online", args=[comp.pk])).content.decode()
    assert 'data-kind="track"' in hub and 'data-kind="jump"' in hub and 'data-value="throw"' in hub and 'data-sex="M"' in hub
    assert "спринтер00" in hub                                             # поиск по спортсмену
    assert 'data-people="' in hub and "Спринтер00" in hub and 'class="ol-found" hidden' in hub   # раскрытие по фамилии
    assert 'data-filter="mine"' in hub and "online.js" in hub
    assert client.get(reverse("lynx:online", args=[comp.pk]), HTTP_HX_REQUEST="true").status_code == 200


def test_pick_day():
    days = {date(2027, 2, 20): [], date(2027, 2, 21): []}
    assert board.pick_day(days, date(2027, 2, 21)) == date(2027, 2, 21)
    assert board.pick_day(days, date(2027, 1, 1)) == date(2027, 2, 20)
    assert board.pick_day(days, date(2027, 3, 1)) == date(2027, 2, 21)
    assert board.pick_day({}, date(2027, 3, 1)) is None


def test_summary_across_heats_ranks_by_time():
    blocks = [{"label": "Забег 1", "rows": [{"result": "7.10", "place": 1}, {"result": "DNF", "place": None}]},
              {"label": "Забег 2", "rows": [{"result": "7.05", "place": 1}, {"result": "7.10", "place": 2},
                                            {"result": "1:02.30", "place": 3}]}]
    rows = board.summary_rows(blocks)
    assert [(r["overall"], r["result"], r["heat_label"]) for r in rows] == [
        (1, "7.05", "Забег 2"), (2, "7.10", "Забег 1"), (2, "7.10", "Забег 2"), (4, "1:02.30", "Забег 2"),
        (None, "DNF", "Забег 1")]                  # без времени тоже в сводной, внизу


def test_field_attempts_with_track_event_number_do_not_mix_into_running_event(db, admin_client, client, comp):
    """Тестовые попытки FieldLynx пришли с номером вида, который в программе у бега: у бега попыток быть не может."""
    admin_client.post(reverse("protocols:build", args=[comp.pk]))
    comp.published = True
    comp.start_published_at = timezone.now()
    comp.save()
    run60 = comp.events.get(discipline__code="run-60")
    run60.lynx_number = 7
    run60.save()
    LiveAttempt.objects.create(competition=comp, event_no=7, round=1, bib=12, name="Jenny Adams", team="Houston",
                               attempt=1, kind="X")
    assert _statuses(comp)[("run-60", 1)] == "start"
    page = client.get(reverse("lynx:online_event", args=[comp.pk, run60.pk])).content.decode()
    assert "Jenny Adams" not in page
    assert "Jenny Adams" not in client.get(reverse("lynx:online", args=[comp.pk])).content.decode()   # зрителям нет
    hub = admin_client.get(reverse("lynx:online", args=[comp.pk])).content.decode()
    assert "Jenny Adams" in hub and "не из программы" in hub             # секретарь видит их отдельно
    assert "Спринтер" not in hub.split("не из программы")[1].split("ol-filters")[0]              # без стартового списка бега
    LiveRun.objects.create(competition=comp, event_no=555, round=1, heat=1, finished=True, event_name="Boys 3000 Meter",
                           rows=[{"place": 1, "lane": 1, "bib": 1507, "name": "Enrique Torres", "status": "",
                                  "team": "Silver Crk", "time": "8:47.57"}])
    public = client.get(reverse("lynx:online", args=[comp.pk])).content.decode()
    assert "Torres" not in public and "Boys 3000" not in public           # левый забег FinishLynx зрителям не виден
    assert "Torres" in admin_client.get(reverse("lynx:online", args=[comp.pk])).content.decode()


def test_filter_kind():
    assert [board.filter_kind(g) for g in ("run", "hurdles", "relay", "jump_h", "jump_v", "throw", "combined")] == [
        "track", "track", "track", "jump", "jump", "throw", "combined"]


def test_yandex_metrika_only_when_counter_is_set(db, client, settings):
    settings.YANDEX_METRIKA_ID = ""
    assert "mc.yandex.ru" not in client.get("/").content.decode()
    settings.YANDEX_METRIKA_ID = "12345678"
    page = client.get("/").content.decode()
    assert "tag.js?id=12345678" in page and "ym(12345678" in page
    settings.YANDEX_METRIKA_ID = "12345678<script>"
    assert "mc.yandex.ru" not in client.get("/").content.decode()       # только цифры


def test_now_running_names_the_heat_and_drops_it_30_seconds_after_results(db, admin_client, client, comp):
    admin_client.post(reverse("protocols:build", args=[comp.pk]))
    comp.published = True
    comp.start_published_at = timezone.now()
    comp.save()
    men = comp.events.get(discipline__code="run-60")
    men.lynx_number = 9
    men.save()
    first = LiveRun.objects.create(competition=comp, event=men, event_no=9, round=1, heat=1, finished=False, rows=[])
    ingest.note_clock(comp, "3.2")                       # на табло FinishLynx бежит время забега
    hub = reverse("lynx:online", args=[comp.pk])
    page = client.get(hub).content.decode()
    assert "Сейчас идёт" in page and "забег 1 из 2" in page
    first.finished = True
    first.save()
    now = timezone.now()
    running = lambda at: board.now_running(board.schedule(comp, now=at))  # noqa: E731
    item = running(now + timedelta(seconds=5))[0]
    assert item["on_air"]["finished"] and item["on_air"]["heat"] == 1 and 0 < item["on_air"]["refresh_in"] <= 30
    assert "data-refresh-in" in client.get(hub).content.decode()
    later = running(now + timedelta(seconds=31))[0]["on_air"]              # через 30 секунд: ждём следующий забег
    assert later["heat"] == 2 and later.get("next") and not later["finished"]
    assert _statuses(comp)[("run-60", 1)] == "live"                       # сверху и в расписании одно и то же
    # открыли забег 2, потом другой вид: на дорожке только последний открытый
    second = LiveRun.objects.create(competition=comp, event=men, event_no=9, round=1, heat=2, finished=False, rows=[])
    assert [i["on_air"]["heat"] for i in running(now + timedelta(seconds=40))] == [2]
    second.finished = True
    second.save()
    assert running(timezone.now() + timedelta(seconds=31)) == []           # последний забег круга: через 30 секунд ушёл
    assert _statuses(comp, now=timezone.now() + timedelta(seconds=31))[("run-60", 1)] == "unofficial"
    assert second.pk


def test_field_event_leaves_live_a_minute_after_all_attempts_are_made(db, admin_client, comp):
    rows = [(bib, n, D("6.50") if n != 2 else None, "", D(0)) for bib in (1, 2, 3) for n in range(1, 7)]
    assert board.field_complete("jump_h", rows)
    assert not board.field_complete("jump_h", rows[:-1])                  # у финалиста нет шестой попытки
    assert not board.field_complete("throw", [(1, 1, D("15"), "", D(0))])
    nine = [(bib, n, D("6.50"), "", D(0)) for bib in range(1, 10) for n in range(1, 4)]
    assert not board.field_complete("jump_h", nine)                       # впереди попытки 4-6 у восьми лучших
    final = nine + [(bib, n, None, "", D(0)) for bib in range(1, 9) for n in range(4, 7)]
    assert board.field_complete("jump_h", final)                          # девятый закончил после трёх
    high = [(1, 0, None, "O", D("2.00")), (1, 0, None, "XXX", D("2.05")), (2, 0, None, "XO", D("2.00")),
            (2, 0, None, "X-", D("2.05")), (2, 0, None, "XX", D("2.10"))]
    assert board.field_complete("jump_v", high)
    assert not board.field_complete("jump_v", high[:-1] + [(3, 0, None, "O", D("2.00"))])
    admin_client.post(reverse("protocols:build", args=[comp.pk]))
    lj = comp.events.get(discipline__code="long-jump")
    lj.lynx_number = 15
    lj.save()
    for n in range(1, 7):
        LiveAttempt.objects.create(competition=comp, event=lj, event_no=15, round=1, bib=1, attempt=n, mark=D("7.00"))
    assert _statuses(comp)[("long-jump", 3)] == "live"
    assert _statuses(comp, now=timezone.now() + timedelta(seconds=61))[("long-jump", 3)] == "unofficial"


def test_latest_results_show_three_best_across_heats(db, admin_client, comp):
    admin_client.post(reverse("protocols:build", args=[comp.pk]))
    comp.published = True
    comp.save()
    event = comp.events.get(discipline__code="run-60")
    items = list(HeatEntry.objects.filter(heat__event=event).order_by("heat__number", "position"))
    assert len({i.heat_id for i in items}) > 1
    for n, item in enumerate(items):
        item.result_value = D("7.50") - D(n) / 100
        item.save()
    results_apply.recompute_event(event)
    admin_client.post(reverse("protocols:confirm", args=[event.pk]))
    event.refresh_from_db()
    leaders = board.round_leaders(event, items[0].heat.round)
    assert [r["place"] for r in leaders] == [1, 2, 3]
    assert [r["result"] for r in leaders] == sorted(r["result"] for r in leaders)


def test_opening_another_event_moves_live_to_it(db, admin_client, comp):
    admin_client.post(reverse("protocols:build", args=[comp.pk]))
    comp.published = True
    comp.start_published_at = timezone.now()
    comp.save()
    men = comp.events.get(discipline__code="run-60")
    men.lynx_number = 9
    men.save()
    LiveRun.objects.create(competition=comp, event=men, event_no=9, round=1, heat=1, finished=True, rows=[])
    assert _statuses(comp)[("run-60", 1)] == "live"                       # впереди забег 2
    LiveRun.objects.create(competition=comp, event_no=777, round=1, heat=1, finished=False, rows=[])
    assert _statuses(comp)[("run-60", 1)] == "unofficial"                 # на дорожке уже другой вид


def test_schedule_order_live_then_upcoming_then_done_and_live_day_opens():
    assert board.pick_day({date(2027, 2, 20): [{"status": "start"}], date(2027, 2, 21): [{"status": "live"}]},
                          date(2026, 11, 12)) == date(2027, 2, 21)


def test_schedule_rows_sorted_by_state(db, admin_client, comp):
    admin_client.post(reverse("protocols:build", args=[comp.pk]))
    comp.start_published_at = timezone.now()
    comp.save()
    run60 = comp.events.get(discipline__code="run-60")
    run60.results_official_at = timezone.now()
    run60.save()
    items = [i for day in board.schedule(comp).values() for i in day]
    statuses = [i["status"] for i in items]
    assert statuses[-1] == "official" and statuses.index("official") > statuses.index("start")


def test_each_heat_has_its_own_state_and_wind_only_as_number(db, admin_client, client, comp):
    admin_client.post(reverse("protocols:build", args=[comp.pk]))
    comp.published = True
    comp.start_published_at = timezone.now()
    comp.save()
    event = comp.events.get(discipline__code="run-60")
    event.lynx_number = 9
    event.save()
    LiveRun.objects.create(competition=comp, event=event, event_no=9, round=1, heat=1, finished=True,
                           wind="ВЕТЕР НЕ ИЗМЕРЯЛСЯ", rows=[])
    LiveRun.objects.create(competition=comp, event=event, event_no=9, round=1, heat=2, finished=False, wind="+1.2 м/с",
                           rows=[])
    ingest.note_clock(comp, "5.1")
    blocks = board.event_view(event)["rounds"][0]["blocks"]
    assert [(b["state"], b["wind"]) for b in blocks] == [("unofficial", ""), ("live", "+1.2 м/с")]
    page = client.get(reverse("lynx:online_event", args=[comp.pk, event.pk])).content.decode()
    assert "НЕ ИЗМЕРЯЛСЯ" not in page and page.count('class="st live"') == 1


def test_header_has_no_online_item_even_with_live_competitions(db, client, comp):
    from apps.competitions.models import Competition

    comp.published, comp.lynx_live = True, True
    comp.save()
    other = Competition.objects.get(pk=comp.pk)
    other.pk = None
    other.name = "Второй старт"
    other.save()
    page = client.get("/").content.decode()
    # «Онлайн» убран из шапки: ссылки на онлайн-страницу на главной нет, вход — со страницы соревнования
    assert "nav-live" not in page and reverse("lynx:online", args=[comp.pk]) not in page


def test_field_finished_has_no_one_on_sector_and_six_columns(db, admin_client, client, comp):
    from apps.lynx.models import LiveState

    admin_client.post(reverse("protocols:build", args=[comp.pk]))
    comp.published = True
    comp.start_published_at = timezone.now()
    comp.save()
    lj = comp.events.get(discipline__code="long-jump")
    lj.lynx_number = 15
    lj.save()
    items = list(HeatEntry.objects.filter(heat__event=lj).select_related("entry_row").order_by("position"))
    for n, item in enumerate(items, start=701):
        item.entry_row.bib = n
        item.entry_row.save()
    bibs = [i.entry_row.bib for i in items]
    LiveAttempt.objects.create(competition=comp, event=lj, event_no=15, bib=bibs[0], attempt=1, mark=D("6.10"),
                               wind=D("1.2"))
    LiveState.objects.create(competition=comp, notebook=1, event_no=15, bib=bibs[1], name="Второй", attempt=1,
                             called_at=timezone.now())
    url = reverse("lynx:online_event", args=[comp.pk, lj.pk])
    page = client.get(url).content.decode()
    assert page.count('<th class="att-col">') == 6 and 'att-wind">+1.2' in page and "live-row-now" in page
    for bib in bibs:
        for n in range(1, 7):
            LiveAttempt.objects.update_or_create(competition=comp, event=lj, event_no=15, bib=bib, attempt=n,
                                                 defaults={"mark": D("6.00")})
    LiveAttempt.objects.update(updated_at=timezone.now() - timedelta(seconds=10))
    page = client.get(url).content.decode()
    assert "live-row-now" not in page and "live-row-next" not in page and "Сейчас на секторе" not in page


def test_online_update_for_guests_is_one_page_per_data_version(db, comp, client, monkeypatch, settings):
    """Гостям обновление онлайна из кеша, пока данные не менялись; после сохранения (push.notify) — свежая страница.
    Пока свежую считает один запрос, остальные получают прошлую с X-Online-Stale."""
    from django.core.cache import cache

    from apps.lynx.services import push

    settings.GUEST_PAGE_CACHE = True
    comp.published = True
    comp.save()
    monkeypatch.setattr("time.time", lambda: 1_000_000.0)                 # 10-секундное окно не меняется
    calls = []
    real = board.schedule
    monkeypatch.setattr(board, "schedule", lambda *a, **k: calls.append(1) or real(*a, **k))
    url = reverse("lynx:online", args=[comp.pk])
    hx = {"HTTP_HX_REQUEST": "true"}
    assert client.get(url, **hx).status_code == 200 and len(calls) == 1
    client.get(url, **hx)
    assert len(calls) == 1                                                 # из кеша
    push.notify(comp.pk, {"t": "tables"})
    ver = f"{push.version(comp.pk)}.{int(1_000_000.0 // 10)}"
    cache.add(f"pc:lock:{ver}:hx:{url}", 1, 15)                              # свежую уже считает другой запрос
    stale = client.get(url, **hx)
    assert stale["X-Online-Stale"] == "1" and len(calls) == 1
    cache.delete(f"pc:lock:{ver}:hx:{url}")
    client.get(url, **hx)
    assert len(calls) == 2                                                 # новая версия посчитана


def test_guest_full_page_from_cache_gets_own_csrf_token(db, comp, client, settings):
    """Полная страница из кеша: у каждого гостя свой CSRF-токен, вошедшим кеш не отдаётся."""
    import re

    from django.test import Client

    settings.GUEST_PAGE_CACHE = True
    comp.published = True
    comp.save()
    url = reverse("lynx:online", args=[comp.pk])
    first = Client().get(url).content.decode()
    second_client = Client()
    second = second_client.get(url).content.decode()
    tok = re.compile(r'"X-CSRFToken": "([A-Za-z0-9]+)"')
    assert tok.search(first) and tok.search(second) and tok.search(first).group(1) != tok.search(second).group(1)
    assert "csrftoken" in second_client.cookies                              # куки для токена выставлены


def test_event_update_answers_204_until_its_own_event_changes(db, admin_client, client, comp, monkeypatch):
    """Обновление страницы вида: метка в ответе, с той же меткой — 204 без пересчёта. Результат другого вида метку
    не меняет, своего — меняет; изменение без вида (неизвестно какого) обновляет все виды."""
    from apps.lynx.services import push

    admin_client.post(reverse("protocols:build", args=[comp.pk]))
    comp.published = True
    comp.save()
    monkeypatch.setattr("time.time", lambda: 1_000_000.0)
    first, second = list(comp.events.all()[:2])
    url = reverse("lynx:online_event", args=[comp.pk, first.pk])
    hx = {"HTTP_HX_REQUEST": "true"}
    page = client.get(url, **hx)
    tag = page["X-Online-Tag"]
    assert page.status_code == 200 and tag
    assert client.get(url, HTTP_X_ONLINE_HAVE=tag, **hx).status_code == 204
    push.notify(comp.pk, {"t": "tables"}, event_id=second.pk)              # результат другого вида
    assert client.get(url, HTTP_X_ONLINE_HAVE=tag, **hx).status_code == 204
    push.notify(comp.pk, {"t": "tables"}, event_id=first.pk)               # результат этого вида
    page = client.get(url, HTTP_X_ONLINE_HAVE=tag, **hx)
    assert page.status_code == 200 and page["X-Online-Tag"] != tag
    tag = page["X-Online-Tag"]
    push.notify(comp.pk, {"t": "tables"})                                  # неизвестно какой вид
    assert client.get(url, HTTP_X_ONLINE_HAVE=tag, **hx).status_code == 200
    # полная страница метку не ставит и 204 не отдаёт
    assert client.get(url, HTTP_X_ONLINE_HAVE=tag).status_code == 200
    # через 15 секунд метка меняется сама: статусы по времени доходят без новых данных
    tag = client.get(url, **hx)["X-Online-Tag"]
    monkeypatch.setattr("time.time", lambda: 1_000_020.0)
    assert client.get(url, HTTP_X_ONLINE_HAVE=tag, **hx).status_code == 200


def test_tie_on_last_final_place_gets_q_only_after_final_is_formed(db, admin_client, comp):
    """Равенство на последнем проходном месте (9.21 и 9.21): q только бесспорным, спорному после состава финала."""
    admin_client.post(reverse("protocols:build", args=[comp.pk]))
    event = comp.events.get(discipline__code="run-60")
    admin_client.post(reverse("protocols:toggle_rounds", args=[event.pk]))
    admin_client.post(reverse("protocols:set_advance", args=[event.pk]), {"mode": "final", "final-time": 4})
    items = list(HeatEntry.objects.filter(heat__event=event).order_by("heat__number", "position"))
    for n, item in enumerate(items):
        item.result_value = D("7") + D(min(n, 3)) / 10 + D(max(n - 3, 0))     # 7.0 7.1 7.2 7.3 7.3 ... 4-й и 5-й равны
        item.save()
    items[4].result_value = D("7.3")
    items[4].save()
    results_apply.recompute_event(event)
    event.refresh_from_db()
    heats = list(event.heats.filter(round=Heat.Round.HEATS).prefetch_related("entries"))
    marks = board.projected_qualifiers(event, Heat.Round.HEATS, heats)
    assert set(marks) == {items[0].entry_row_id, items[1].entry_row_id, items[2].entry_row_id}   # спорным нет
    # финал опубликован с пятым (жребий): q у него, у четвёртого нет, хотя круг ещё неофициальный
    final = Heat.objects.create(event=event, round=Heat.Round.FINAL, number=1)
    for lane, item in enumerate([items[0], items[1], items[2], items[4]], start=3):
        HeatEntry.objects.create(heat=final, entry_row=item.entry_row, athlete=item.athlete, position=lane)
    assert board.qualifiers(event, Heat.Round.HEATS)[items[4].entry_row_id] == "q"
    assert items[3].entry_row_id not in board.qualifiers(event, Heat.Round.HEATS)


def test_open_heat_is_live_only_while_its_clock_runs(db, admin_client, comp):
    """Рождественские старты 21.12: судьи за час до старта запустили пробный забег, он висел в лайве.
    Забег в лайве, только пока с табло FinishLynx приходит бегущее время; время перестало меняться — через минуту ушёл."""
    from django.core.cache import cache

    admin_client.post(reverse("protocols:build", args=[comp.pk]))
    comp.published = True
    comp.start_published_at = timezone.now()
    comp.save()
    men = comp.events.get(discipline__code="run-60")
    men.lynx_number = 9
    men.save()
    cache.delete(ingest._clock_key(comp.pk))
    LiveRun.objects.create(competition=comp, event=men, event_no=9, round=1, heat=1, finished=False, rows=[])
    running = lambda at: board.now_running(board.schedule(comp, now=at))  # noqa: E731
    now = timezone.now()
    assert running(now) == [] and _statuses(comp, now=now)[("run-60", 1)] != "live"     # открыт, но время не идёт
    ingest.handle_role(comp, "finish_board", 0, "T\x02   1.2\x03")                     # время пошло
    ingest.handle_role(comp, "finish_board", 0, "T\x02   1.3\x03")
    assert running(now)[0]["on_air"]["heat"] == 1 and _statuses(comp, now=now)[("run-60", 1)] == "live"
    ingest.handle_role(comp, "finish_board", 0, "T\x02   1.3\x03")                     # то же время: стоит
    later = now + timedelta(seconds=61)
    assert running(later) == [] and _statuses(comp, now=later)[("run-60", 1)] != "live"
