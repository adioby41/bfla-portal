"""Чемпионат ветеранов: группы, коэффициенты WMA 2023, абсолютный результат, снаряды, зачёт.

Эталон — протоколы ЧРБ среди ветеранов 2026 (tests/fixtures/expected_masters_2026.json)."""

import json
from datetime import date
from decimal import Decimal, InvalidOperation
from pathlib import Path

import pytest

from apps.scoring.services import masters as M
from apps.scoring.services import wa

FIX = json.loads((Path(__file__).parent / "fixtures" / "expected_masters_2026.json").read_text(encoding="utf-8"))
DAYS = {"indoor": [date(2026, 2, 28)], "outdoor": [date(2026, 6, 27), date(2026, 6, 28)]}
ROWS = [dict(zip(FIX["columns"], r)) for r in FIX["rows"]]


def _dob(text):
    d, m, y = map(int, text.split("."))
    return date(y, m, d)


def _value(text, event):
    """«8,28», «1.53,54», «23.34,09», высота в см «185»."""
    try:
        if event == "high-jump":
            return Decimal(text) / 100
        parts = text.replace(",", ".").split(".")
        if len(parts) == 3:
            return Decimal(parts[0]) * 60 + Decimal(f"{parts[1]}.{parts[2]}")
        if len(parts) == 4:
            return Decimal(parts[0]) * 3600 + Decimal(parts[1]) * 60 + Decimal(f"{parts[2]}.{parts[3]}")
        return Decimal(".".join(parts))
    except InvalidOperation:
        return None


def test_age_on_day_and_group():
    assert M.age_on(date(1991, 12, 16), date(2026, 2, 28)) == 34
    assert M.age_on(date(1955, 1, 3), date(2026, 2, 28)) == 71
    assert M.age_on(date(1965, 2, 28), date(2026, 2, 28)) == 61          # в день рождения уже исполнилось
    g = M.age_group("M", 34)
    assert (g.label, g.out_of_competition, g.title) == ("М30-34", True, "Возрастная группа 30-34 (Вне конкурса)")
    g = M.age_group("F", 90)
    assert (g.label, g.out_of_competition, g.title) == ("Ж90-94", False, "Возрастная группа 90-94")
    assert M.age_group("M", 19).label == "М15-19"
    assert not M.age_group("M", 31, min_age=30).out_of_competition


def test_ages_and_groups_match_protocols():
    for r in ROWS:
        age = M.age_on(_dob(r["dob"]), DAYS[r["kind"]][0])
        assert r["age"] in {M.age_on(_dob(r["dob"]), d) for d in DAYS[r["kind"]]}, r
        g = M.age_group(r["sex"], r["age"])
        assert f"{g.low}-{g.high}" == r["group"], r
        assert age is not None


def test_wma_factors_match_protocols():
    """882 строки двух протоколов: коэффициент WMA 2023 на год возраста совпадает до 4-го знака."""
    assert M.has_factors()
    for r in ROWS:
        assert M.factor(r["sex"], r["event"], r["age"]) == Decimal(r["coef"]), r


def test_short_track_uses_same_column():
    assert M.factor("M", "run-200-sh", 64) == M.factor("M", "run-200", 64) == Decimal("0.8090")
    assert M.factor("M", "walk-3km", 70) == Decimal("0.7482")
    assert M.factor("M", "run-60", 20) == Decimal(1)             # моложе таблицы


# Два результата из 804, где протокол (Excel) округлил абсолютный результат иначе: 2,00 × 1,2825 = 2,565 → 2,56
# и 21,75 × 1,5103 = 32,849 → 32,84. Портал округляет до сотой по обычным правилам: 2,57 и 32,85.
EXCEL_ROUNDING = {("long-jump", "2,00", "1.2825"), ("discus", "21,75", "1.5103")}


def test_age_graded_matches_protocols():
    checked = 0
    for r in ROWS:
        value, expected = _value(r["result"], r["event"]), _value(r["graded"], r["event"]) if r["graded"] else None
        if value is None or expected is None or (r["event"], r["result"], r["coef"]) in EXCEL_ROUNDING:
            continue
        lower = r["event"].startswith(("run-", "walk-"))
        assert M.age_graded(value, Decimal(r["coef"]), lower, Decimal("0.01")) == expected, r
        checked += 1
    assert checked > 790


def test_team_points_are_wa_points_of_age_graded_mark():
    """Очки командного зачёта 2026: таблицы WA 2025 (в зале — шорт-трек) за абсолютный результат."""
    assert wa.points("M", "run-60", Decimal("7.08")) == 898
    assert wa.points("M", "run-200-sh", Decimal("21.76")) == 1021
    assert wa.points("M", "run-800-sh", Decimal("113.54")) == 980
    assert wa.points("M", "high-jump", Decimal("2.06")) == 967
    assert wa.points("F", "shot-put", Decimal("6.90")) == 395


def test_weight_throw_points_wma_formula():
    """Метание веса: формула WMA (Appendix B) A·(M−B)^C, M — абсолютный результат."""
    assert M.weight_points("M", Decimal("19.06")) == int(47.8338 * (19.06 - 1.5) ** 1.05)
    assert M.weight_points("F", Decimal("6.61")) == int(44.2593 * (6.61 - 1.5) ** 1.05)
    assert M.weight_points("M", Decimal("1.2")) == 0


def test_rank_lines_groups_and_absolute():
    L = M.Line
    lines = [L("a", "M", date(1986, 8, 11), Decimal("7.88"), order=3),       # 39: 7.73
             L("b", "M", date(1961, 8, 21), Decimal("8.28"), order=5),       # 64: 7.08
             L("c", "M", date(1991, 12, 16), Decimal("7.50"), order=1),      # 34: вне конкурса
             L("d", "M", date(1987, 7, 13), Decimal("8.04"), order=6),       # 38
             L("e", "M", date(1962, 8, 6), None)]                            # 63, DNS
    out = M.rank_lines(lines, date(2026, 2, 28), "run-60", True, Decimal("0.01"))
    by = {ln.key: ln for ln in out}
    assert [ln.key for ln in out] == ["c", "a", "d", "b", "e"]               # в/к первыми, затем группы по возрасту
    assert by["c"].place is None and by["c"].abs_place is None and by["c"].group.out_of_competition
    assert (by["a"].place, by["d"].place, by["b"].place, by["e"].place) == (1, 2, 1, None)
    assert (by["b"].graded, by["b"].abs_place, by["a"].abs_place, by["d"].abs_place) == (Decimal("7.08"), 1, 2, 3)


def test_rank_lines_field_tie_by_protocol_order():
    """Равный результат в технике: место в группе по итоговому протоколу вида (там равенство по попыткам)."""
    L = M.Line
    lines = [L("a", "M", date(1969, 7, 1), Decimal("1.65"), order=2), L("b", "M", date(1969, 6, 1), Decimal("1.65"), order=1)]
    out = M.rank_lines(lines, date(2026, 2, 28), "high-jump", False, Decimal("0.01"))
    assert {ln.key: ln.place for ln in out} == {"a": 2, "b": 1}
    assert {ln.key: ln.abs_place for ln in out} == {"a": 1, "b": 1}


@pytest.mark.parametrize("sex,code,age,indoor,text", [
    ("M", "shot-put", 63, False, "5 кг"), ("M", "shot-put", 45, False, "7,26 кг"), ("M", "shot-put", 84, True, "3 кг"),
    ("F", "shot-put", 77, False, "2 кг"), ("M", "javelin", 55, False, "700 г"), ("M", "discus", 61, False, "1 кг"),
    ("M", "weight-throw", 70, True, "7,26 кг"), ("F", "weight-throw", 45, True, "9,08 кг"),
    ("M", "hurdles-110", 52, False, "100 м, 91,4 см"), ("F", "hurdles-60", 41, True, "60 м, 76,2 см"),
    ("M", "hurdles-60", 63, True, "60 м, 84 см"), ("F", "hurdles-100", 37, False, "100 м, 84 см"),
    ("M", "steeple-2000", 62, False, "2000 м, 76,2 см"),
    ("M", "run-60", 50, True, ""),
])
def test_implements_by_age(sex, code, age, indoor, text):
    assert M.implement(sex, code, age, indoor) == text


def test_team_standings_best_men_and_women():
    S = M.Scored
    res = [S(1, "Минск", "M", 781), S(2, "Минск", "M", 745), S(3, "Минск", "M", 719), S(4, "Минск", "M", 658),
           S(5, "Минск", "M", 629), S(6, "Минск", "M", 593), S(7, "Минск", "F", 826), S(8, "Минск", "F", 810),
           S(9, "Минск", "F", 718), S(10, "Минск", "F", 650), S(11, "", "M", 990), S(12, "Брест", "M", 0)]
    rows = M.team_standings(res, best_men=5, best_women=3)
    assert len(rows) == 1
    t = rows[0]
    assert (t.men, t.women, t.total, t.place) == (3532, 2354, 5886, 1)       # мужчины как у г.Минска в зале 2026
    assert len(t.counted) == 8


# ─── протокол и зачёт на соревновании ───────────────────────────────────────────────────────────────

MASTERS_TABLE = """Вид\tПол\tЗабег\tДорожка\t№\tФамилия\tИмя\tДата рождения\tКоманда
60 м\tМ\t1\t1\t83\tЖумадилов\tВалерий\t21.08.1961\tМинская
60 м\tМ\t1\t2\t25\tКаранкевич\tАндрей\t21.08.1969\tГродненская
60 м\tМ\t1\t3\t72\tГуц\tВалерий\t11.08.1986\tг.Минск
60 м\tМ\t1\t4\t145\tТерехин\tАнатолий\t16.12.1991\tг.Минск
60 м\tЖ\t1\t5\t18\tЖукова\tИрина\t31.03.1986\tМинская
Толкание ядра\tМ\t\t1\t207\tВечерский\tИгорь\t21.02.1963\tВитебская
Толкание ядра\tМ\t\t2\t212\tШведов\tВасилий\t21.02.1987\tГомельская"""


@pytest.fixture
def masters_comp(db):
    from datetime import datetime

    from django.utils import timezone

    from apps.competitions.models import AgeGroup, Competition, CompetitionEvent, Discipline

    day = date(2026, 2, 28)
    tz = timezone.get_current_timezone()
    comp = Competition.objects.create(
        name="Чемпионат РБ среди ветеранов", city="Минск", season="indoor", start_date=day, end_date=day,
        entries_deadline=datetime(2026, 2, 27, tzinfo=tz), entries_mode="open", team_scoring=True, masters=True)
    group = AgeGroup.objects.create(competition=comp, category="MAS")
    for code, sex, hour in (("run-60", "M", 10), ("run-60", "F", 10), ("shot-put", "M", 12)):
        CompetitionEvent.objects.create(competition=comp, discipline=Discipline.objects.get(code=code), age_group=group,
                                        sex=sex, start_at=datetime(2026, 2, 28, hour, tzinfo=tz))
    return comp


def _enter_results(comp):
    from apps.entries.services import open_start
    from apps.protocols.models import HeatEntry
    from apps.protocols.services import results_apply

    report = open_start.import_rows(comp, open_start.read_table(text=MASTERS_TABLE))
    assert report.added == 7, report.problems
    marks = {"Жумадилов": "8.28", "Каранкевич": "8.11", "Гуц": "7.88", "Терехин": "7.50", "Жукова": "8.90",
             "Вечерский": "10.51", "Шведов": "11.54"}
    for item in HeatEntry.objects.filter(heat__event__competition=comp).select_related("athlete"):
        mark = marks[item.athlete.last_name]
        if item.heat.event.discipline.code == "shot-put":
            item.attempts = [{"m": "X", "w": ""}, {"m": mark, "w": ""}]
        else:
            item.result_value, item.result = Decimal(mark), mark
        item.save()
    for event in comp.events.all():
        results_apply.recompute_event(event)
        event.results_official_at = event.start_at
        event.save(update_fields=["results_official_at"])


def test_masters_protocol_and_team_standings(masters_comp, admin_client):
    from io import BytesIO

    from django.urls import reverse
    from pypdf import PdfReader

    from apps.protocols.services import masters_doc

    _enter_results(masters_comp)
    run = masters_comp.events.get(discipline__code="run-60", sex="M")
    response = admin_client.get(reverse("protocols:event_results_pdf", args=[run.pk]))
    text = "".join(p.extract_text() for p in PdfReader(BytesIO(response.content)).pages)
    for part in ("Возрастная группа 30-34 (Вне конкурса)", "Возрастная группа 55-59", "Возрастная группа 60-64",
                 "0,8556", "7.08", "в/к"):
        assert part in text, part
    shot = masters_comp.events.get(discipline__code="shot-put")
    text = "".join(p.extract_text() for p in PdfReader(BytesIO(
        admin_client.get(reverse("protocols:event_results_pdf", args=[shot.pk])).content)).pages)
    assert "ядро 5 кг" in text and "ядро 7,26 кг" in text and "13.53" in text       # 10,51 × 1,2871
    st = masters_doc.competition_standings(masters_comp)
    teams = {t["team"]: t for t in st["teams"]}
    assert teams["Минская"]["men"] == 898                                          # 60 м 7,08 → 898 очков WA
    assert teams["Минская"]["women"] > 0
    assert "г.Минск" in teams and teams["г.Минск"]["men"] == wa.points("M", "run-60", Decimal("7.73"))  # Терехин в/к
    assert teams["Витебская"]["men"] == wa.points("M", "shot-put", Decimal("13.53"))
    page = admin_client.get(reverse("competitions:detail", args=[masters_comp.pk]) + "?tab=team").content.decode()
    assert "лучших результатов мужчин" in page and "Минская" in page
    # онлайн: группа рядом с командой и абсолютный результат под результатом
    run = masters_comp.events.get(discipline__code="run-60", sex="M")
    online = admin_client.get(reverse("lynx:online_event", args=[masters_comp.pk, run.pk])).content.decode()
    assert "М30-34 в/к" in online and "абс. " in online


@pytest.mark.parametrize("code,sex,birth,indoor,note", [
    ("shot-put", "M", date(1963, 5, 1), False, "ядро 5 кг (U18)"),
    ("shot-put", "M", date(1985, 5, 1), False, ""),
    ("javelin", "F", date(1970, 5, 1), False, "копьё 500 г (U18)"),
    ("weight-throw", "M", date(1980, 5, 1), False, "вес 15,88 кг"),
    ("hurdles-110", "M", date(1980, 5, 1), False, "барьеры 99,1 см (U20)"),
    ("hurdles-60", "M", date(1963, 5, 1), True, "барьеры 84 см"),
    ("hurdles-100", "F", date(1989, 5, 1), False, ""),
    ("hurdles-400", "M", date(1980, 5, 1), False, ""),
])
def test_masters_card_note(code, sex, birth, indoor, note):
    from apps.athletes.services.portal_results import masters_note

    assert masters_note(code, sex, birth, date(2026, 6, 27), indoor) == note


def test_veterans_section(db, client):
    """Раздел «Ветераны»: лучшие по группам (свой снаряд, без молодых), рейтинг по абсолютному результату."""
    from django.core.cache import cache
    from django.urls import reverse

    from apps.athletes.models import Athlete, ProtocolResult, Region
    from apps.competitions.models import Discipline

    cache.clear()
    region = Region.objects.first()
    shot, run = Discipline.objects.get(code="shot-put"), Discipline.objects.get(code="run-100")

    def athlete(last, birth):
        return Athlete.objects.create(last_name=last, first_name="Иван", sex="M", birth_date=birth, region=region)

    old, mid, young = athlete("Старый", date(1963, 3, 1)), athlete("Средний", date(1984, 3, 1)), athlete("Молодой", date(2000, 1, 1))

    def res(a, d, value, implement="", wind=None):
        ProtocolResult.objects.create(athlete=a, discipline=d, result=value, value=Decimal(value), date=date(2026, 6, 27),
                                      competition="ЧРБ ветеранов", implement=implement, wind=wind)
    res(old, shot, "12.00", "ядро 5 кг (U18)")          # М60-64, свой снаряд
    res(old, shot, "11.00")                             # 7,26 кг — не для группы 60-64
    res(mid, shot, "14.00")                             # М40-44 со взрослым ядром
    res(young, shot, "17.00")                           # не ветеран
    res(old, run, "13.00")
    res(mid, run, "11.50")
    res(mid, run, "11.00", wind=Decimal("2.5"))         # попутный ветер — не в зачёт
    url = reverse("athletes:veterans")
    page = client.get(url + "?t=best&s=M&v=out").content.decode()
    assert "М60-64" in page and "12.00" in page and "11.00" not in page and "Молодой" not in page
    assert "М40-44" in page and "14.00" in page and "11.50" in page
    page = client.get(url + f"?t=rating&s=M&v=out&d={run.pk}&y=2026").content.decode()
    # 13.00 × 0,8254 (М63) = 10.73 лучше, чем 11.50 × 0,9537 (М42) = 10.97
    assert page.index("Старый") < page.index("Средний") and "10.73" in page and "10.97" in page
    assert client.get(url + "?t=events").status_code == 200


def test_veterans_rows_cache_and_forget(db, django_assert_max_num_queries):
    """Раздел «Ветераны»: один проход считает и зал, и стадион; новые результаты (forget) видны сразу."""
    from django.core.cache import cache

    from apps.athletes.models import Athlete, ProtocolResult, Region
    from apps.athletes.services import veterans as V
    from apps.competitions.models import Discipline

    cache.clear()
    a = Athlete.objects.create(last_name="Ветеран", first_name="Иван", sex="M", birth_date=date(1970, 1, 1),
                               region=Region.objects.first())
    run60, run100 = Discipline.objects.get(code="run-60"), Discipline.objects.get(code="run-100")
    ProtocolResult.objects.create(athlete=a, discipline=run60, result="7.90", value=Decimal("7.90"),
                                  date=date(2026, 2, 1), competition="Зал")
    ProtocolResult.objects.create(athlete=a, discipline=run100, result="12.50", value=Decimal("12.50"),
                                  date=date(2026, 6, 1), competition="Стадион", wind=Decimal("2.0"))
    assert [r.result for r in V.rows("M", True)] == ["7.90"]
    with django_assert_max_num_queries(0):
        assert [r.result for r in V.rows("M", False)] == ["12.50"]      # уже в кэше после первого прохода
    ProtocolResult.objects.create(athlete=a, discipline=run100, result="12.40", value=Decimal("12.40"),
                                  date=date(2026, 7, 1), competition="Стадион 2")
    assert len(V.rows("M", False)) == 1
    V.forget()
    assert sorted(r.result for r in V.rows("M", False)) == ["12.40", "12.50"]
    assert V.rows("M", False)[0].region == a.region.name


def test_veterans_link_not_published(db, client):
    """Ссылку на раздел «Ветераны» нигде не публикуем (Дима, 14.12.2026); страница работает, но закрыта от поиска."""
    from django.urls import reverse

    url = reverse("athletes:veterans")
    for page in ("athletes:records", "competitions:home"):
        assert f'href="{url}' not in client.get(reverse(page)).content.decode()
    assert 'name="robots" content="noindex' in client.get(url).content.decode()
