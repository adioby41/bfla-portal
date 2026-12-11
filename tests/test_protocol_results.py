"""Результаты из архивных протоколов: загрузка в карточки, дубли, карточка, объединение профилей."""

from datetime import date

from django.urls import reverse

from apps.accounts.models import Region
from apps.athletes.models import Athlete, ProtocolResult
from apps.athletes.services import merge
from apps.athletes.services.protocol_results import load


def mk(last="Стукало", first="Кирилл", dob=date(2010, 9, 20), sex="M"):
    return Athlete.objects.create(last_name=last, first_name=first, sex=sex, birth_date=dob,
                                  region=Region.objects.get(name="Брестская"))


def rec(**kw):
    data = {"file": "2025__апрель__Кардапольцева.pdf", "comp": "V Открытый турнир по спортивной ходьбе",
            "date": "2025-04-05", "code": "walk-2km", "sex": "M", "round": "", "header": "Спортивная ходьба 2000 м. Юноши",
            "last": "Стукало", "first": "Кирилл", "dob": "2010-09-20", "result": "8:54.6", "value": 534.6, "wind": "",
            "place": 1}
    data.update(kw)
    return data


def test_load_matches_athletes_and_skips_doubtful(db):
    a = mk()
    mk("Иванов", "Пётр")
    stats = load([rec(), rec(last="СТУКАЛО", code="run-60", result="8.10", value=8.1, wind="+1.2"),
                  rec(last="Нетакого"), rec(sex="F", code="run-100", value=15.0, result="15.0"),
                  rec(last="Иванов", first="Петр", dob="2010-09-20", code="run-60", value=9.0, result="9.0"),
                  rec(file="2025__май__Masters.pdf", code="run-200", value=30.0, result="30.0")])
    assert stats["добавлено"] == 3 and stats["нет в базе"] == 1 and stats["пол вида ≠ пол спортсмена"] == 1
    assert stats["ветераны / Топаем-Бегаем"] == 1
    r = a.protocol_results.get(discipline__code="run-60")
    assert r.result == "8.10" and float(r.wind) == 1.2 and r.date == date(2025, 4, 5)
    assert load([rec()])["уже есть"] == 1 and ProtocolResult.objects.count() == 3


def test_profile_shows_results_by_season(db, client):
    a = mk()
    load([rec(), rec(date="2026-01-10", code="run-60", result="7.95", value=7.95)])
    page = client.get(reverse("athletes:detail", args=[a.pk])).content.decode()
    assert "Результаты" in page and "8:54.6" in page and "7.95" in page and "V Открытый турнир" in page
    assert 'class="row-gap season-pills" data-target="res-table"' in page and 'data-year="2026"' in page


def test_merge_keeps_one_copy_of_same_result(db):
    a, b = mk(), mk(dob=date(2010, 9, 21))
    load([rec(), rec(dob="2010-09-21"), rec(dob="2010-09-21", code="run-60", result="8.10", value=8.1)])
    merge.merge(a, b, typo=True)
    assert a.protocol_results.count() == 2


def test_implement_note_from_protocol_or_age():
    from apps.athletes.services.protocol_results import implement_note as note

    day = date(2026, 5, 1)
    assert note("shot-put", "M", date(2000, 1, 1), day) == ""                         # взрослый
    assert note("shot-put", "M", date(2009, 1, 1), day, "5 кг") == "ядро 5 кг (U18)"    # из протокола
    assert note("shot-put", "M", date(2009, 1, 1), day, "7,26 кг") == ""
    assert note("shot-put", "M", date(2009, 1, 1), day) == "ядро 5 кг (U18)"
    assert note("javelin", "M", date(2007, 1, 1), day) == ""                           # U20: копьё 800 г как у взрослых
    assert note("discus", "M", date(2007, 1, 1), day) == "диск 1,75 кг (U20)"
    assert note("shot-put", "F", date(2007, 1, 1), day) == ""                          # юниорки: ядро 4 кг
    assert note("shot-put", "F", date(2009, 1, 1), day, "7,26 кг") == "ядро 3 кг (U18)"  # невозможный вес
    assert note("javelin", "F", date(2012, 1, 1), day) == "копьё 500 г (U18)"
    assert note("hammer", "M", date(2013, 1, 1), day, "3 кг") == "молот 3 кг (U14)"
    assert note("hurdles-60", "M", date(2008, 1, 1), day) == "барьеры 99,1 см (U20)"
    assert note("hurdles-60", "F", date(2008, 1, 1), day) == ""                        # юниорки: взрослые барьеры
    assert note("hurdles-60-sh", "F", date(2010, 1, 1), day) == "барьеры 76,2 см (U18)"
    assert note("hurdles-400", "M", date(2008, 1, 1), day) == ""
    assert note("hurdles-110", "M", date(1999, 1, 1), day) == ""
    assert note("run-100", "M", date(2012, 1, 1), day) == ""
    assert note("shot-put", "F", date(2013, 1, 1), day) == "ядро 2 кг (U14)"          # U14/U16: нормы федерации
    assert note("shot-put", "M", date(2013, 1, 1), day) == "ядро 3 кг (U14)"
    assert note("discus", "M", date(2013, 1, 1), day) == "диск 1 кг (U16)"
    assert note("discus", "F", date(2013, 1, 1), day) == "диск 750 г (U16)"
    assert note("hammer", "F", date(2013, 1, 1), day) == "молот 2 кг (U14)"
    assert note("javelin", "M", date(2013, 1, 1), day) == "копьё 500 г (U14)"
    assert note("javelin", "F", date(2013, 1, 1), day) == "копьё 400 г (U14)"
    assert note("hurdles-60", "M", date(2013, 1, 1), day) == "барьеры 76,2 см (U14)"
    assert note("hurdles-60-sh", "F", date(2013, 1, 1), day) == "барьеры 76,2 см (U18)"
    assert note("hurdles-300", "M", date(2013, 1, 1), day) == "барьеры 76,2 см (U14)"
    assert note("hurdles-300", "F", date(2013, 1, 1), day) == "барьеры 76,2 см (U14)"
    assert note("hurdles-60", "M", date(2011, 1, 1), day) == "барьеры U16"
    assert note("shot-put", "M", date(2011, 1, 1), day) == "ядро 4 кг (U16)"
    assert note("discus", "M", date(2011, 1, 1), day) == "диск 1 кг (U16)"
    assert note("javelin", "M", date(2011, 1, 1), day) == "копьё 700 г (U18)"
    assert note("hammer", "F", date(2011, 1, 1), day) == "молот 3 кг (U18)"
    assert note("steeple-2000", "M", date(2009, 1, 1), day) == "барьеры 83,8 см (U18)"
    assert note("steeple-2000", "F", date(2009, 1, 1), day) == ""
    # взрослая секция без веса — взрослый снаряд даже у юниора; вес из протокола всё равно главнее
    assert note("hammer", "M", date(2008, 1, 1), day, adult=True) == ""
    assert note("hammer", "M", date(2008, 1, 1), day, "6 кг", adult=True) == "молот 6 кг (U20)"
    assert note("hurdles-110", "M", date(2008, 1, 1), day, adult=True) == ""


def test_adult_section():
    from apps.athletes.services.protocol_results import adult_section
    assert adult_section("Метание молота. Мужчины | Рек.РБ 86,73 (2005 год)")
    assert adult_section("Молот", "Открытый чемпионат Республики Беларусь по легкой атлетике")
    assert adult_section("Молот", "Открытый Кубок Республики Беларусь по легкой атлетике")
    assert not adult_section("Метание молота. Юниоры")
    assert not adult_section("Метание молота. Юноши | 1 группа (1998-1999г.р.)")
    assert not adult_section("Молот", "Открытое первенство Республики Беларусь (юниоры, юниорки)")
    assert not adult_section("Молот", "Открытый Кубок и открытое первенство Республики Беларусь по длинным метаниям")
    assert not adult_section("Толкание ядра Мужчины",
                             "Олимпийские дни молодежи Республики Беларусь среди юношей и девушек 1993-1994 г.р.")
    assert adult_section("Толкание ядра. Мужчины", "Чемпионат и первенство Республики Беларусь (юниоры)")


def test_rebuild_bests_prefers_adult_implement_and_skips_wind(db):
    from apps.athletes.models import PersonalBest, SeasonBest
    from apps.athletes.services.protocol_results import rebuild_bests
    from apps.competitions.models import Discipline

    a = mk(dob=date(2007, 3, 1))
    sp = dict(code="shot-put", header="Толкание ядра. Юноши", dob="2007-03-01")
    load([rec(**sp, date="2025-05-01", result="15.10", value=15.1, weight="5 кг"),     # U18, 5 кг
          rec(**sp, date="2026-05-01", result="13.40", value=13.4),                    # U20 по возрасту: 6 кг
          rec(**sp, date="2026-06-01", result="13.80", value=13.8),
          rec(code="run-100", dob="2007-03-01", date="2026-06-01", result="10.90", value=10.9, wind="+2.4"),   # попутный: не в ЛР
          rec(code="run-100", dob="2007-03-01", date="2026-06-02", result="11.05", value=11.05, wind="+1.0")])
    shot = Discipline.objects.get(code="shot-put")
    PersonalBest.objects.create(athlete=a, discipline=Discipline.objects.get(code="run-100"), result="10.99",
                                date=date(2025, 7, 1), source="https://worldathletics.org/")   # внешний ЛР лучше: остаётся
    stats = rebuild_bests()
    pb = PersonalBest.objects.get(athlete=a, discipline=shot)
    assert pb.result == "13.80" and pb.implement == "ядро 6 кг (U20)"
    assert PersonalBest.objects.get(athlete=a, discipline__code="run-100").result == "10.99"
    assert SeasonBest.objects.get(athlete=a, discipline=shot, season=2025).implement == "ядро 5 кг (U18)"
    assert stats["ЛР: новых"] == 1 and stats["ЛР: остался прежний"] == 1
    assert rebuild_bests()["ЛР: остался прежний"] == 2                                # повторный пересчёт ничего не портит


def test_load_drops_impossible_results_and_test_formats(db):
    from apps.athletes.models import NationalRecord
    from apps.competitions.models import Discipline

    lj = Discipline.objects.get(code="long-jump")
    NationalRecord.objects.create(category="U18", sex="M", discipline=lj, result="7.66", value="7.660")
    NationalRecord.objects.create(category="RB", sex="M", discipline=lj, result="8.33", value="8.330")
    kid = mk(dob=date(2013, 1, 1))
    ljr = dict(code="long-jump", dob="2013-01-01", date="2026-04-01", header="длина юноши", file="2026__апрель__Гродненская.pdf")
    good = [rec(**ljr, result=f"4.{i:02d}", value=4 + i / 100) for i in range(30)]
    stats = load(good + [rec(**ljr, result="9.00", value=9.0)])          # 9 м у 13-летнего: ошибка разбора
    assert stats["лучше рекорда своей категории"] == 1 and kid.protocol_results.count() == 30
    stats = load([rec(**{**ljr, "header": "длина девушки", "file": "x.pdf"}, result="6.90", value=6.9),
                  rec(**{**ljr, "header": "длина девушки", "file": "x.pdf"}, result="4.10", value=4.1)])
    assert stats["вид в протоколе разобран неверно"] == 2                     # половина «рекордов»: весь вид в сторону
    assert load([rec(file="2025__ноябрь__Школиада.pdf")])["тестирования и многоборья"] == 1
    assert load([rec(header="Связка №8. Тройной прыжок с места")])["тестирования и многоборья"] == 1


def test_hand_timed_results_never_become_bests(db):
    from apps.athletes.models import PersonalBest
    from apps.athletes.services.protocol_results import rebuild_bests
    from apps.competitions.models import Discipline

    a = mk()
    run = dict(code="run-60", header="60 метров. Юноши")
    load([rec(**run, date="2026-01-14", result="8.9", value=8.9),            # ручное: быстрее, но не в ЛР
          rec(**run, date="2026-02-01", result="9.05", value=9.05),
          rec(code="run-200", date="2026-01-14", result="28.3", value=28.3)])
    PersonalBest.objects.create(athlete=a, discipline=Discipline.objects.get(code="run-100"), result="13.1",
                                value=13.1, date=date(2025, 6, 1))           # старый ручной ЛР снимается
    stats = rebuild_bests()
    assert PersonalBest.objects.get(athlete=a, discipline__code="run-60").result == "9.05"
    assert not PersonalBest.objects.filter(athlete=a, discipline__code__in=["run-200", "run-100"]).exists()
    assert stats["ручной хронометраж: не в ЛР и СБ"] == 2 and stats["ЛР: снято с ручным временем"] == 1
    assert a.protocol_results.count() == 3                                    # в результатах ручное остаётся


def test_no_mark_statuses_and_record_badges(db, client):
    from apps.athletes.models import NationalRecord, PersonalBest
    from apps.athletes.services.protocol_results import rebuild_bests
    from apps.competitions.models import Discipline

    a = mk("Волков", "Матвей", dob=date(2004, 3, 13))
    pv = dict(code="pole-vault", last="Волков", first="Матвей", dob="2004-03-13", header="Прыжок с шестом. Мужчины")
    stats = load([rec(**pv, date="2026-02-21", result="6.01", value=6.01, place=1),
                  rec(**pv, date="2026-08-05", result="NM", value=None, place=None),
                  rec(**pv, date="2026-08-05", result="NM", value=None, place=None),       # таблица попыток: дубль
                  rec(**pv, date="2026-07-22", result="DNS", value=None)])
    assert stats["добавлено"] == 3 and stats["повтор старта в протоколе"] == 1
    rebuild_bests()
    assert PersonalBest.objects.get(athlete=a).result == "6.01"                         # NM и DNS в ЛР не идут
    disc = Discipline.objects.get(code="pole-vault")
    for cat in ("RB", "U23"):
        NationalRecord.objects.create(category=cat, sex="M", discipline=disc, source_name="Шест", result="6.01",
                                      value="6.010", athletes="Волков Матвей", date=date(2026, 2, 20))
    page = client.get(reverse("athletes:detail", args=[a.pk])).content.decode()
    assert page.count('<span class="rec-tag">NR</span>') >= 2 and '<span class="rec-tag">NU23R</span>' in page
    assert ">NM<" in page or "NM</td>" in page or "NM" in page
    assert 'data-year="2026">2026 (3)</button>' in page


def test_results_and_attempts_tables_are_one_start(db):
    a = mk("Котковец", "Алексей", dob=date(1998, 6, 7))
    jt = dict(code="javelin", last="Котковец", first="Алексей", dob="1998-06-07", header="Метание копья. Мужчины",
              result="83.73", value=83.73)
    stats = load([rec(**jt, date="2026-08-06", place=None), rec(**jt, date="2026-08-05", place=1),
                  rec(**jt, date="2026-08-20", place=2)])                          # через две недели — другой старт
    assert stats["повтор старта в протоколе"] == 1
    assert sorted((r.date.isoformat(), r.place) for r in a.protocol_results.all()) == [("2026-08-05", 1), ("2026-08-20", 2)]


def test_results_found_by_former_surname(db):
    a = mk("Таранда", "Карина", dob=date(1999, 2, 10), sex="F")
    a.former_names = "Демидик"
    a.save()
    hj = dict(code="high-jump", first="Карина", dob="1999-02-10", sex="F", header="Прыжок в высоту. Женщины")
    stats = load([rec(**hj, last="Демидик", date="2023-06-01", result="1.90", value=1.9),
                  rec(**hj, last="Таранда", date="2026-02-01", result="1.94", value=1.94)])
    assert stats["добавлено"] == 2 and a.protocol_results.count() == 2


def test_impossible_time_skipped(db):
    mk()
    stats = load([rec(code="run-800", result="2:91.64", value=211.64), rec(code="run-800", result="2:11.64", value=131.64)])
    assert stats["невозможное время (секунд 60 и больше)"] == 1 and stats["добавлено"] == 1


def test_summary_and_heat_rows_are_one_start(db):
    a = mk()
    w = dict(code="walk-10km", date="2025-05-17", result="43:12", value=2592, place=2)
    stats = load([rec(**w, round=""), rec(**w, round="забеги"), rec(**{**w, "result": "43:30", "value": 2610}, round="забеги"),
                  rec(**{**w, "result": "43:30", "value": 2610}, round="финал")])
    # 43:30 в забеге и в финале — одно время из двух таблиц: остаётся забег
    assert stats["добавлено"] == 2 and stats["повтор старта в протоколе"] == 1 and stats["финал = забег: копия убрана"] == 1
    assert load([rec(**w, round="забеги", file="другой.pdf")])["уже есть"] == 1     # уже есть без раунда
    assert a.protocol_results.count() == 2


def test_year_only_and_wrong_dob_found_by_birth_year(db):
    a = mk("Граборенко", "Эльвира", dob=date(1997, 1, 9), sex="F")
    a.former_names = "Герман"
    a.save()
    mk("Иванова", "Анна", dob=date(2000, 1, 1), sex="F"); mk("Иванова", "Анна", dob=date(2000, 5, 5), sex="F")
    base = dict(code="run-60", sex="F", header="60 м. Девушки")
    stats = load([rec(**base, last="Герман", first="Эльвира", dob="", yob=1997, result="8.00", value=8.0, date="2014-02-18"),
                  rec(**base, last="Герман", first="Эльвира", dob="1997-06-19", result="7.90", value=7.9, date="2016-02-18"),
                  rec(**base, last="Иванова", first="Анна", dob="", yob=2000, result="8.10", value=8.1),           # две такие
                  rec(**base, last="Герман", first="Эльвира", dob="", yob=1997, result="7.80", value=7.8,
                      file="2023__2023 в России__x.pdf")])                                                  # Россия: нет
    assert a.protocol_results.count() == 2 and stats["найден по году рождения"] == 2


def test_final_copy_of_heat_time_dropped(db):
    a = mk(dob=date(2004, 5, 11))
    h = dict(code="hurdles-60", dob="2004-05-11", date="2022-12-22", header="60 м с/б")
    stats = load([rec(**h, round="", result="8.73", value=8.73), rec(**h, round="финал", result="8.96", value=8.96),
                  rec(**h, round="забеги", result="8.96", value=8.96)])
    assert stats["финал = забег: копия убрана"] == 1
    assert sorted((r.round, r.result) for r in a.protocol_results.all()) == [("забеги", "8.96"), ("финал", "8.73")]


def test_round_written_only_when_event_had_several_rounds():
    from apps.athletes.services.protocol_results import blank_single_round

    one = [{"file": "a", "code": "walk-3km", "sex": "M", "round": "забеги"}, {"file": "a", "code": "walk-3km", "sex": "M", "round": ""}]
    two = [{"file": "a", "code": "run-100", "sex": "M", "round": "забеги"}, {"file": "a", "code": "run-100", "sex": "M", "round": "финал"}]
    assert blank_single_round(one + two) == 1
    assert [r["round"] for r in one] == ["", ""]
    assert [r["round"] for r in two] == ["забеги", "финал"]


def test_field_events_have_qualification_not_heats(db):
    from apps.athletes.services.protocol_results import FIELD_CODES

    assert "javelin" in FIELD_CODES and "run-100" not in FIELD_CODES


def test_rebuild_bests_drops_best_whose_result_was_deleted(db):
    """Результат удалён или аннулирован — ЛР/СБ из протоколов, построенный на нём, пересчитывается или снимается."""
    from apps.athletes.models import PersonalBest, ProtocolResult, SeasonBest
    from apps.athletes.services.protocol_results import rebuild_bests

    a = mk(dob=date(1976, 7, 12))
    sp = dict(code="shot-put", header="Толкание ядра. Мужчины", dob="1976-07-12")
    load([rec(**sp, date="2010-07-14", result="22.09", value=22.09),
          rec(**sp, date="2003-08-23", result="21.69", value=21.69),
          rec(code="run-100", header="100 м. Мужчины", dob="1976-07-12", date="2012-06-01", result="10.90", value=10.9, wind="+1.0")])
    rebuild_bests()
    assert PersonalBest.objects.get(athlete=a, discipline__code="shot-put").result == "22.09"
    ProtocolResult.objects.filter(athlete=a, date=date(2010, 7, 14)).update(result="DQ", value=None)   # аннулирован
    ProtocolResult.objects.filter(athlete=a, discipline__code="run-100").delete()                       # удалён
    stats = rebuild_bests(athlete_ids=[a.pk])
    assert PersonalBest.objects.get(athlete=a, discipline__code="shot-put").result == "21.69"
    assert not PersonalBest.objects.filter(athlete=a, discipline__code="run-100").exists()
    assert not SeasonBest.objects.filter(athlete=a, season=2010).exists()
    assert stats["ЛР: пересчитано (прежнего результата нет)"] == 1 and stats["ЛР: снято (результата больше нет)"] == 1


def test_active_dot_on_profile(db, client):
    from datetime import timedelta
    from django.utils import timezone
    from apps.athletes.models import ProtocolResult
    from apps.competitions.models import Discipline
    a = mk(dob=date(2000, 1, 1))
    Athlete.objects.filter(pk=a.pk).update(wa_url="https://worldathletics.org/athletes/belarus/x-1")   # без результатов карточка публично скрыта
    page = client.get(reverse("athletes:detail", args=[a.pk])).content.decode()
    assert 'class="act-dot"' in page and "act-dot on" not in page                  # не выступал — серый
    ProtocolResult.objects.create(athlete=a, discipline=Discipline.objects.get(code="run-100"), result="11.00",
                                  value=11, date=timezone.localdate() - timedelta(days=100), competition="Кубок")
    assert a.is_current and "act-dot on" in client.get(reverse("athletes:detail", args=[a.pk])).content.decode()


def test_current_coach_on_profile(db, client):
    from apps.athletes.models import Coach
    a = mk(dob=date(1997, 1, 9))
    Athlete.objects.filter(pk=a.pk).update(wa_url="https://worldathletics.org/athletes/belarus/x-1")   # без результатов карточка публично скрыта
    old, new = Coach.objects.create(last_name="Мясников", first_name="Виктор"), Coach.objects.create(last_name="Веренич", first_name="Елена")
    a.coaches.add(old, new)
    page = client.get(reverse("athletes:detail", args=[a.pk])).content.decode()
    assert "Тренеры:" in page and "Тренер: " not in page
    a.current_coaches.add(new)
    page = client.get(reverse("athletes:detail", args=[a.pk])).content.decode()
    assert "Тренер: " in page and "Все тренеры" in page


def test_walk_track_vs_road():
    from apps.athletes.services.protocol_results import walk_code
    assert walk_code("walk-10km", "Спортивная ходьба 10 км. Женщины") == "walk-10km"          # шоссе
    assert walk_code("walk-10km", "Спортивная ходьба 10000 м. Мужчины") == "walk-10000"       # стадион
    assert walk_code("walk-3km", "3000м с/х Заход 1") == "walk-3000"
    assert walk_code("walk-5km", "Ходьба 5000 м. Женщины", indoor=True) == "walk-5000-sh"   # манеж
    assert walk_code("walk-5km", "5 000 метров спортивная ходьба") == "walk-5000"
    assert walk_code("walk-35km", "35 000 м") == "walk-35km"
    assert walk_code("run-100", "100 м") == "run-100"


def test_registry_active_filter_and_dots(db, client):
    from datetime import timedelta
    from django.utils import timezone
    from apps.competitions.models import Discipline
    a, b = mk(last="Действующий", dob=date(2000, 1, 1)), mk(last="Бывший", dob=date(1990, 1, 1))
    Athlete.objects.filter(pk=b.pk).update(wa_url="https://worldathletics.org/athletes/belarus/x-1")   # без результатов карточка публично скрыта
    ProtocolResult.objects.create(athlete=a, discipline=Discipline.objects.get(code="run-100"), result="11.00",
                                  value=11, date=timezone.localdate() - timedelta(days=30), competition="Кубок")
    page = client.get(reverse("athletes:registry"), {"active": "1"}).content.decode()
    assert "Действующий" in page and "Бывший" not in page and "act-dot sm on" in page
    page = client.get(reverse("athletes:registry")).content.decode()
    assert "Бывший" in page and 'name="active"' in page                       # чекбокс снят — все


def test_registry_shows_region_belarus(db, client):
    blr, _ = Region.objects.get_or_create(name="Беларусь", defaults={"kind": Region.Kind.COUNTRY})
    Region.objects.filter(pk=blr.pk).update(kind=Region.Kind.COUNTRY)
    a = mk(last="Зверева", dob=date(1960, 11, 16))
    a.region = blr; a.save()
    assert "Зверева" in client.get(reverse("athletes:registry"), {"q": "Зверева"}).content.decode()


def test_school_page_now_and_past(db, client):
    from datetime import timedelta
    from django.utils import timezone
    from apps.athletes.models import AthleteSchool, SportsSchool
    from apps.competitions.models import Discipline
    reg = Region.objects.first()
    sch = SportsSchool.objects.create(name="ГУ «СДЮШОР № 3 г. Слонима»", region=reg)
    now = mk(last="Действующая", dob=date(2005, 1, 1)); now.school = sch; now.save()
    ProtocolResult.objects.create(athlete=now, discipline=Discipline.objects.get(code="run-100"), result="12.00",
                                  value=12, date=timezone.localdate() - timedelta(days=10), competition="Кубок")
    left = mk(last="Ушедшая", dob=date(1999, 1, 1))
    Athlete.objects.filter(pk=left.pk).update(wa_url="https://worldathletics.org/athletes/belarus/x-1")   # без результатов карточка публично скрыта
    AthleteSchool.objects.create(athlete=left, school=sch, kind="early", last_year=2023)
    page = client.get(reverse("athletes:school", args=[sch.pk])).content.decode()
    assert page.index("Действующая") < page.index("Ранее в учреждении") < page.index("Ушедшая")
    assert "первое учреждение</span>" in page
    assert "Начало занятий: <a" in client.get(reverse("athletes:detail", args=[left.pk])).content.decode()
    assert sch.name in client.get(reverse("athletes:schools")).content.decode()


def test_left_belarus_is_not_current(db, client):
    from datetime import timedelta
    from django.utils import timezone
    from apps.competitions.models import Discipline
    a = mk(last="Ушла", dob=date(1996, 11, 19))
    ProtocolResult.objects.create(athlete=a, discipline=Discipline.objects.get(code="run-100"), result="11.50",
                                  value=11.5, date=timezone.localdate() - timedelta(days=30), competition="Кубок")
    a.left_on = date(2023, 8, 5); a.left_note = "выступает за Польшу"; a.save()
    assert not a.is_current
    page = client.get(reverse("athletes:detail", args=[a.pk])).content.decode()
    assert "Выступления за Беларусь до 05.08.2023" in page and "выступает за Польшу" in page
    assert "Ушла" not in client.get(reverse("athletes:registry"), {"active": "1"}).content.decode()


def test_profile_shows_bests_on_youth_implements(db, client):
    from decimal import Decimal

    from apps.athletes.services.protocol_results import rebuild_bests
    from apps.competitions.models import Discipline

    a = mk("Дубик", "Антон", date(1993, 3, 3))
    shot = Discipline.objects.get(code="shot-put")
    for res, day, impl in (("11.38", date(2012, 5, 16), ""), ("14.56", date(2010, 5, 5), "ядро 5 кг (U18)"),
                           ("14.00", date(2010, 6, 5), "ядро 5 кг (U18)"), ("16.10", date(2009, 6, 5), "ядро 3 кг (U16)")):
        ProtocolResult.objects.create(athlete=a, discipline=shot, result=res, value=Decimal(res), date=day,
                                      competition="Старт", implement=impl)
    rebuild_bests([a.pk])
    rows = client.get(reverse("athletes:detail", args=[a.pk])).context["pb_implements"]
    assert [(r.implement, r.result) for r in rows] == [("ядро 5 кг (U18)", "14.56"), ("ядро 3 кг (U16)", "16.10")]


def test_implement_by_competition_group():
    """Вес снаряда и барьеров — по группе соревнований (Дима, 05.12.2026): 2011 г.р. в группе 2010-2011 бросает 5 кг."""
    from apps.athletes.services.protocol_results import implement_note as note

    day = date(2026, 6, 17)
    assert note("hammer", "M", date(2011, 1, 22), day) == "молот 4 кг (U16)"                 # группа не указана
    assert note("hammer", "M", date(2011, 1, 22), day, section="Молот юноши 2010-2011 г.р.") == "молот 5 кг (U18)"
    assert note("shot-put", "F", date(2013, 10, 27), day, section="девушки 2012-2013 гг.р.") == "ядро 3 кг (U18)"
    assert note("hammer", "M", date(2011, 1, 22), day, "4 кг", section="юноши 2010-2011") == "молот 4 кг (U16)"
    assert note("hurdles-60", "F", date(2011, 1, 1), day, section="Девушки U18") == "барьеры 76,2 см (U18)"
    assert note("shot-put", "M", date(2011, 1, 1), day, section="Первенство 2026 года") == "ядро 4 кг (U16)"
    assert note("discus", "M", date(2007, 4, 8), day, section="Юноши 2011-2012г.р.") == "диск 1,75 кг (U20)"  # старше группы
    d20 = date(2020, 6, 12)
    assert note("discus", "M", date(2005, 5, 12), d20, section="метание диска юниоры 2001-02 гг.р.") == "диск 1,75 кг (U20)"
    assert note("discus", "M", date(2002, 5, 12), d20, section="метание диска юниоры 2001-02 гг.р.") == "диск 1,75 кг (U20)"
    assert note("hammer", "F", date(2006, 11, 16), date(2023, 6, 30), section="Девушки 2005 - 2006 гг.р. Метание молота (3кг)") == "молот 3 кг (U18)"
    assert note("hammer", "M", date(2008, 1, 1), date(2023, 6, 30), section="Юноши 2005 - 2006 гг.р. и моложе") == "молот 6 кг (U20)"
    # ОДМ: годы только в названии; младший в старшей группе бросает снаряд группы
    odm = "Олимпийские дни молодежи Брестской области 2009-2010 г.р."
    assert note("hammer", "M", date(2012, 1, 1), date(2026, 6, 10), section="Метание молота. Юноши", competition=odm) == "молот 5 кг (U18)"
    assert note("hammer", "M", date(2012, 1, 1), date(2026, 6, 10), section="Метание молота. Юноши",
                competition="Первенство 2008-2013 г.р.") == "молот 4 кг (U16)"             # широкий диапазон — не группа
    assert note("discus", "F", date(2012, 1, 1), date(2024, 11, 20), section="метание диска девушки 2011 - 2012 г.г.р. (0,750 гр)") == "диск 750 г (U16)"
    assert note("shot-put", "F", date(2000, 8, 8), date(2015, 12, 17), section="толкание ядра девушки 1999-00 г.г.р.") == "ядро 3 кг (U18)"
