"""Аналитика: доступ только администраторам федерации, все вкладки открываются, ключевые расчёты."""

from datetime import date

import pytest
from django.urls import reverse

from apps.accounts.models import Region
from apps.analytics import services as s
from apps.analytics.models import QualifyingStandard
from apps.athletes.models import Athlete, Coach, NationalRecord
from apps.athletes.services.protocol_results import load
from apps.competitions.models import Discipline


@pytest.fixture
def data(db):
    brest, gomel = Region.objects.get(name="Брестская"), Region.objects.get(name="Гомельская")
    people = []
    for i, (region, born) in enumerate([(brest, 1998), (brest, 2009), (gomel, 2000), (gomel, 2009)]):
        people.append(Athlete.objects.create(last_name=f"Бегун{i}", first_name="Иван", sex="M",
                                             birth_date=date(born, 5, 1), region=region))
    coach = Coach.objects.create(last_name="Тренеров", first_name="Иван")
    coach.athletes.add(people[0], people[1])
    recs = []
    for i, a in enumerate(people):
        for j, (day, t) in enumerate([("2025-06-01", 10.9), ("2026-05-01", 10.6), ("2026-06-01", 10.5), ("2026-07-01", 10.7)]):
            if i == 3 and day.startswith("2026"):
                continue                                  # не выступил в 2026: отсев
            v = round(t + i * 0.2, 2)
            recs.append({"file": "x.pdf", "comp": "Чемпионат", "date": day, "code": "run-100", "sex": "M", "round": "",
                         "header": "100 м", "last": a.last_name, "first": "Иван", "dob": a.birth_date.isoformat(),
                         "result": f"{v:.2f}", "value": v, "wind": "", "place": i + 1})
    recs.append({"file": "x.pdf", "comp": "Кубок", "date": "2026-06-05", "code": "run-100", "sex": "M", "round": "",
                 "header": "100 м", "last": "Бегун0", "first": "Иван", "dob": "1998-05-01", "result": "10.2",
                 "value": 10.2, "wind": "", "place": 1})            # ручное время: в топ не идёт
    load(recs)
    NationalRecord.objects.create(category="RB", sex="M", discipline=Discipline.objects.get(code="run-100"),
                                  source_name="100 м", result="10.18", value="10.180")
    QualifyingStandard.objects.create(name="ЧЕ U18", discipline=Discipline.objects.get(code="run-100"), sex="M",
                                      group="U18", result="11.00", season=2026)
    return people


def test_only_federation_admin(client, django_user_model, data):
    assert client.get(reverse("analytics:index")).status_code == 302
    client.force_login(django_user_model.objects.create_user("x", password="p-12345678"))
    assert client.get(reverse("analytics:index")).status_code == 403


@pytest.mark.parametrize("tab", ["overview", "leaders", "athlete", "regions", "ranks", "depth",
                                 "standards", "calendar", "stability", "quality", "competitions",
                                 "rank_audit", "records", "alltime", "juniors", "champs", "pulse", "top_wa",
                                 "reserve", "control"])
def test_all_tabs_render(admin_client, data, tab):
    response = admin_client.get(reverse("analytics:index"), {"tab": tab, "season": 2026, "a": data[0].pk, "b": data[2].pk})
    assert response.status_code == 200


def test_leaders_progression_dropout_and_standards(data):
    d = Discipline.objects.get(code="run-100")
    top = s.leaders(2026, d.pk, "M")["top"]
    assert [b.result for b in top] == ["10.50", "10.70", "10.90"] and top[0].pct_nr == 97.0 and top[0].wa
    assert s.leaders(2026, d.pk, "M", hand=True)["top"][0].result == "10.2"
    prog = s.progression(data[0], d.pk)
    # ручное время в графиках не показывается — только в списке результатов
    assert [p["pb"] for p in prog["points"]] == [True, True, True, False] and not any(p["hand"] for p in prog["points"])
    drop = s.dropout(2026)
    assert drop["was"] == 4 and drop["gone"] == 1
    std = s.standards()
    assert [b.athlete.pk for b in std[0]["athletes"]] == [data[1].pk]   # U18 в 2026: 2009 г.р.
    assert s.coaches_and_schools(2026)[0]["growth"] is not None


def test_new_tabs_content(admin_client, data):
    from apps.athletes.services.archive_competitions import build
    from apps.athletes.services.protocol_results import rebuild_bests

    rebuild_bests(athlete_ids=[a.pk for a in data])
    build()
    page = admin_client.get(reverse("analytics:index"), {"tab": "competitions", "season": 2025}).content.decode()
    assert "Чемпионат" in page and "Все соревнования (1)" in page          # один файл протокола — одно соревнование
    hunt = s.record_hunt.__wrapped__(2026)
    assert hunt[0]["rows"][0]["b"].athlete == data[0] and hunt[0]["rows"][0]["pct"] > 95
    audit = s.rank_audit.__wrapped__(2026, "1")
    assert any(r["athlete"] == data[0] for r in audit)               # 10.50: разряд выше, чем пустой в карточке
    page = admin_client.get(reverse("analytics:index"), {"tab": "alltime", "sex": "M", "d": Discipline.objects.get(code="run-100").pk}).content.decode()
    assert "Бегун0" in page and "10.50" in page
    from apps.analytics.mart import build as build_mart

    build_mart()
    talents = s.talents.__wrapped__(2026)                 # только республиканские старты (уровень архива)
    assert all(t["pct"] > 0 for t in talents)


def test_data_mart_and_pulse(admin_client, data):
    from apps.analytics.mart import build
    from apps.analytics.models import AthleteSeason
    from apps.athletes.services.protocol_results import rebuild_bests

    rebuild_bests(athlete_ids=[a.pk for a in data])
    stats = build()
    assert stats["спортсмен×сезон"] == 7                         # 4 спортсмена в 2025, 3 в 2026
    a0 = AthleteSeason.objects.get(athlete=data[0], season=2026)
    assert a0.pb_improved and a0.last and not a0.first and a0.wa_change > 0
    assert AthleteSeason.objects.get(athlete=data[3], season=2025).last
    p = s.pulse(2026)
    assert p["now"]["active"] == 3 and p["now"]["pb"] == 100.0
    page = admin_client.get(reverse("analytics:index"), {"tab": "pulse", "season": 2026}).content.decode()
    assert "Пульс федерации" in page and "Матрица видов" in page
    r = s.reserve(2026, 2026)
    assert r["plus5"] >= 0 and "M" in r["funnel"]


def test_pulse_records_skip_standards_and_count_performance_once(data):
    d = Discipline.objects.get(code="run-100")
    base = dict(sex="M", discipline=d, result="10.10", value="10.100", athletes="Бегун0 Иван", date=date(2026, 6, 1))
    NationalRecord.objects.create(category="RB", source_name="100м", **base)
    NationalRecord.objects.create(category="U23", source_name="100м", **base)            # тот же результат — один рекорд
    NationalRecord.objects.create(category="U20", sex="M", source_name="2000м", result="5:04.00", value="304.000",
                                  athletes="Исходный результат", date=date(2026, 3, 1))     # норматив, не рекорд
    assert s.pulse(2026)["now"]["records"] == 1


def test_regions_by_year(admin_client, data):
    from apps.athletes.services.protocol_results import rebuild_bests
    rebuild_bests(athlete_ids=[a.pk for a in data])
    yd = s.regions_by_year.__wrapped__()
    assert yd["years"] == [2025, 2026]
    brest = next(r for r in yd["rows"] if r["region"] == "Брестская")
    assert brest["athletes"] == [2, 2] and len(brest["top"]) == 2
    page = admin_client.get(reverse("analytics:index"), {"tab": "regions", "view": "years", "m": "athletes"}).content.decode()
    assert "Регионы по годам" in page and "Брестская" in page and "2009" not in page.split("Регионы по годам")[1][:200]


def test_ranks_by_year_with_region(admin_client, data):
    from apps.athletes.services.protocol_results import rebuild_bests
    rebuild_bests(athlete_ids=[a.pk for a in data])
    allr = s.ranks_by_year.__wrapped__()
    brest = s.ranks_by_year.__wrapped__("Брестская")
    assert [r["year"] for r in allr["rows"]] == [2025, 2026]
    assert all(b["total"] <= a["total"] for a, b in zip(allr["rows"], brest["rows"]))
    page = admin_client.get(reverse("analytics:index"), {"tab": "ranks", "view": "years", "rname": "Брестская"}).content.decode()
    assert "Разряды по годам · Брестская" in page and "Вся Беларусь" in page


def test_record_hunt_gap_text():
    from types import SimpleNamespace as N
    from decimal import Decimal as D
    t = N(unit="time"); m = N(unit="distance")
    assert s._gap_text(D("0"), t)["gap_text"] == "рекорд"
    assert s._gap_text(D("-18.13"), t) == {"gap_text": "лучше на 18.13", "gap_kind": "better"}
    assert s._gap_text(D("143"), t)["gap_text"] == "−2:23.00"
    assert s._gap_text(D("0.35"), m)["gap_text"] == "−0.35 м"


def test_alltime_standard_event_buttons(admin_client, data):
    page = admin_client.get(reverse("analytics:index"), {"tab": "alltime", "sex": "M"}).content.decode()
    assert "Все виды по очкам WA" in page and "110 м с/б" in page and "Десятиборье" in page and "Другие виды" in page
    assert ">2019<" not in page                       # годов нет


def test_talents_percent_growth_on_national_events_only(data):
    from apps.athletes.models import ArchiveCompetition
    assert s.talents.__wrapped__(2026) == []                               # протокол не республиканский — не считается
    ArchiveCompetition.objects.create(name="Чемпионат", start_date=date(2025, 6, 1), end_date=date(2026, 7, 1),
                                      level="national", sources="x.pdf")
    load([{"file": "x.pdf", "comp": "Чемпионат", "date": "2025-08-01", "code": "run-100", "sex": "M", "round": "",
           "header": "100 м", "last": "Бегун1", "first": "Иван", "dob": "2009-05-01", "result": "11.30", "value": 11.3,
           "wind": "", "place": 2}])                                       # прошлый сезон — минимум 2 старта
    rows = s.talents.__wrapped__(2026)
    assert [r["athlete"] for r in rows] == [data[1]]                        # 2009 г.р.; 1998 г.р. — старше U20
    assert rows[0]["prev"] == "11.10" and rows[0]["now"] == "10.70" and rows[0]["pct"] == 3.6
    assert s.talents.__wrapped__(2026, group="throw") == [] and s.talents.__wrapped__(2026, group="run")


def test_anomalies_age_mass_and_ok(admin_client, data):
    from apps.analytics.models import AnomalyOk
    from apps.athletes.models import ProtocolResult
    from django.core.cache import cache
    adult = data[0]                                                  # 1998 г.р.
    for i, v in enumerate([12.0, 12.1, 12.2]):
        load([{"file": "y.pdf", "comp": "Турнир", "date": f"2026-0{i + 3}-01", "code": "run-200", "sex": "M", "round": "",
               "header": "200 м", "last": "Бегун0", "first": "Иван", "dob": "1998-05-01", "result": f"{24 + v:.2f}",
               "value": 24 + v, "wind": "", "place": 1}])
    load([{"file": "z.pdf", "comp": "Турнир", "date": "2026-08-01", "code": "run-200", "sex": "M", "round": "",
           "header": "200 м", "last": "Бегун0", "first": "Иван", "dob": "1998-05-01", "result": "21.00", "value": 21.0,
           "wind": "", "place": 1}])                                       # сильно лучше обычных — аномалия
    cache.clear()
    d = s.anomalies()
    bad = [x for x in d["single"] if x["r"].result == "21.00"]
    assert bad and bad[0]["r"].athlete == adult and not d["mass"]
    admin_client.post(reverse("analytics:index") + "?tab=quality", {"anomaly_ok": str(bad[0]["r"].pk)})
    assert AnomalyOk.objects.filter(result=bad[0]["r"]).exists()
    assert not [x for x in s.anomalies()["single"] if x["r"].result == "21.00"]
    page = admin_client.get(reverse("analytics:index"), {"tab": "quality"}).content.decode()
    assert "Аномалии результатов" in page


def test_championships_places_by_year(admin_client, data):
    from apps.analytics.models import ChampionshipGuest

    assert ChampionshipGuest.objects.count() > 500          # загружены миграцией из data/champ_guests.jsonl
    ChampionshipGuest.objects.all().delete()
    rows = []
    for place, (last, v) in enumerate([("Бегун0", 10.4), ("Бегун1", 10.5), ("Бегун2", 10.6)], 1):
        rows.append({"file": "ch.pdf", "comp": "Открытый чемпионат Республики Беларусь", "date": "2025-07-20", "code": "run-100",
                     "sex": "M", "round": "финал", "header": "100 м. Мужчины", "last": last, "first": "Иван",
                     "dob": {"Бегун0": "1998-05-01", "Бегун1": "2009-05-01", "Бегун2": "2000-05-01"}[last],
                     "result": f"{v:.2f}", "value": v, "wind": "", "place": place})
    load(rows)
    d = Discipline.objects.get(code="run-100")
    ch = s.championships.__wrapped__(d.pk, "M", False)
    assert ch["years"] == [2025] and [c.result if c else None for c in ch["rows"][0]["cells"]] == ["10.40", "10.50", "10.60", None]
    page = admin_client.get(reverse("analytics:index"), {"tab": "champs", "sex": "M", "d": d.pk}).content.decode()
    assert "Чемпионаты Беларуси" in page and "10.40" in page
    # 8-го места в базе нет (иностранец) — берётся из протокола
    from apps.analytics.management.commands.load_champ_guests import load as load_guests

    assert load_guests([{"year": 2025, "indoor": False, "date": "2025-07-20", "code": "run-100", "sex": "M", "place": 8,
                         "result": "10.95", "value": 10.95, "last": "Петров", "first": "Пётр", "affil": "Россия",
                         "source": "ch.pdf"}] * 2)["записано"] == 2
    load_guests([{"year": 2025, "code": "run-100", "sex": "M", "place": 8, "result": "10.95", "value": 10.95,
                  "last": "Петров", "first": "Пётр", "affil": "Россия", "source": "ch.pdf"}])   # повтор файла — замена
    assert ChampionshipGuest.objects.count() == 1
    ch = s.championships.__wrapped__(d.pk, "M", False)
    assert ch["rows"][0]["cells"][3].full_name == "Петров Пётр" and ch["series"][8] == [10.95]
    page = admin_client.get(reverse("analytics:index"), {"tab": "champs", "sex": "M", "d": d.pk}).content.decode()
    assert "Петров Пётр" in page and "(Россия)" in page
    # зал: свой список видов (бег на шорт-треке), переключатель сбрасывает вид
    page = admin_client.get(reverse("analytics:index"), {"tab": "champs", "sex": "M", "indoor": "1"}).content.decode()
    sh = Discipline.objects.get(code="run-400-sh")
    assert f"d={sh.pk}" in page and "Чемпионаты Беларуси в помещении" in page


def test_championships_shared_place_fills_next(data):
    """Делёж: два вторых места, третьего нет — в клетке 3-го места второй из делящих с тем же результатом."""
    from apps.analytics.models import ChampionshipGuest

    ChampionshipGuest.objects.all().delete()
    rows = []
    for last, dob, v, place in [("Бегун0", "1998-05-01", 10.40, 1), ("Бегун1", "2009-05-01", 10.50, 2),
                                ("Бегун2", "2000-05-01", 10.50, 2)]:
        rows.append({"file": "tie.pdf", "comp": "Чемпионат Республики Беларусь", "date": "2024-07-20", "code": "run-100",
                     "sex": "M", "round": "финал", "header": "100 м. Мужчины", "last": last, "first": "Иван", "dob": dob,
                     "result": f"{v:.2f}", "value": v, "wind": "", "place": place})
    load(rows)
    d = Discipline.objects.get(code="run-100")
    ch = s.championships.__wrapped__(d.pk, "M", False)
    cells = ch["rows"][0]["cells"]
    assert [c.result if c else None for c in cells] == ["10.40", "10.50", "10.50", None]
    assert cells[1].athlete_id != cells[2].athlete_id


def test_jump_over_others_growing_junior_not_anomaly():
    from datetime import date
    from apps.analytics.services import jump_over_others
    # pk, -, -, -, value, date — прыжок с шестом, растущий юниор
    rows = [(1, 0, 0, "", 3.60, date(2025, 6, 1)), (2, 0, 0, "", 3.80, date(2025, 8, 1)),
            (3, 0, 0, "", 4.30, date(2026, 5, 19)), (4, 0, 0, "", 4.40, date(2026, 5, 25)),
            (5, 0, 0, "", 4.50, date(2026, 6, 23))]
    diff, best = jump_over_others(rows[4], rows, lower=False)
    assert best == 4.40 and diff < 10
    spike = rows[:4] + [(6, 0, 0, "", 5.20, date(2026, 6, 23))]
    diff, _ = jump_over_others(spike[4], spike, lower=False)
    assert diff > 10
    assert jump_over_others(rows[0], rows[:1] + [(7, 0, 0, "", 3.0, date(2020, 1, 1))], lower=False) == (None, None)


def test_warm_fills_every_default_tab_and_page_says_when(admin_client, data):
    """Ночной пересчёт: все вкладки по умолчанию считаются без ошибок, страница пишет, на какой момент данные.
    Потом вкладки открываются из кеша, а новый результат кеш не сбрасывает — только bump_version (протоколы, ночь)."""
    from apps.analytics import services as s
    from apps.analytics.management.commands.warm_analytics import warm
    from apps.athletes.models import ProtocolResult

    report = warm(lambda line: None)
    assert report["failed"] == [] and len(report["took"]) > 20
    page = admin_client.get("/analytics/?tab=pulse").content.decode()
    assert "Данные на" in page
    before = s._version()
    r = ProtocolResult.objects.first()
    ProtocolResult.objects.create(athlete=r.athlete, discipline=r.discipline, result=r.result, value=r.value,
                                  date=r.date, competition="Новый старт", round="финал-новый")
    assert s._version() == before                       # результат с соревнований кеш аналитики не сбрасывает
    s.bump_version()
    assert s._version() != before


@pytest.mark.parametrize("old, new", [("coaches", "orgs"), ("talents", "peers"), ("age", "reserve"), ("goal", "goal")])
def test_removed_and_moved_tabs_redirect(admin_client, data, old, new):
    """Убранные дубли и вкладки с другой страницы ведут на нужную вкладку (старые ссылки не ломаются)."""
    r = admin_client.get(reverse("analytics:index"), {"tab": old, "season": 2026})
    assert r.status_code == 302 and f"tab={new}" in r.url and "season=2026" in r.url
    assert admin_client.get(r.url).status_code == 200


def test_menu_sections(admin_client, data):
    body = admin_client.get(reverse("analytics:index"), {"tab": "leaders"}).content.decode()
    for label in ("Сезон", "Спортсмены", "Резерв", "Сборная", "Тренеры и регионы", "Данные", "Лидеры сезона"):
        assert label in body
    assert "Кто лучший в виде" in body                      # строка «на что отвечает»


def test_top_wa_all_events_all_ages(admin_client, data):
    """Топ по очкам WA: все виды и возрасты вместе, одна строка на спортсмена; без очков (детский снаряд,
    молот «длиннее нормы») в список не попадают."""
    young = data[1]                                        # 2009 г.р., в 2026 — U18
    recs = [{"file": "x.pdf", "comp": "Кубок", "date": "2026-07-10", "code": "long-jump", "sex": "M", "round": "",
             "header": "Длина", "last": young.last_name, "first": "Иван", "dob": young.birth_date.isoformat(),
             "result": "7.90", "value": 7.90, "wind": "+1.0", "place": 1},
            {"file": "x.pdf", "comp": "Кубок", "date": "2026-07-10", "code": "long-jump", "sex": "M", "round": "",
             "header": "Длина", "last": data[0].last_name, "first": "Иван", "dob": data[0].birth_date.isoformat(),
             "result": "8.40", "value": 8.40, "wind": "+2.5", "place": 1}]     # попутный ветер: не в счёт
    load(recs)
    s.bump_version()
    top = s.top_wa(2026, "M")
    assert top[0]["athlete"].pk == young.pk and top[0]["group"] == "U18" and top[0]["discipline"] == "Прыжок в длину"
    assert len({r["athlete"].pk for r in top}) == len(top)
    assert [r["wa"] for r in top] == sorted((r["wa"] for r in top), reverse=True)
    assert all(r["result"] != "8.40" for r in top)
    every = s.top_wa(2026, "M", per_athlete=False)
    assert len([r for r in every if r["athlete"].pk == young.pk]) == 2          # длина и 100 м
    assert s.top_wa(2026, "F") == []
    page = admin_client.get(reverse("analytics:index"), {"tab": "top_wa", "season": 2026}).content.decode()
    assert "Топ-10 по очкам WA" in page and young.full_name in page and "женщины" in page
