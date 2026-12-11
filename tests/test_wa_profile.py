"""Профиль World Athletics: достижения, результаты (без дублей), сверка СБ."""

from datetime import date

from django.urls import reverse

from apps.accounts.models import Region
from apps.athletes.models import Athlete
from apps.athletes.services.protocol_results import load
from apps.athletes.services.wa_profile import discipline_code, import_profile

DATA = {
    "url": "https://worldathletics.org/athletes/belarus/maksim-nedasekau-14650634",
    "basic": {"familyName": "NEDASEKAU", "givenName": "Maksim", "birthDate": "21 JAN 1998"},
    "honours": [{"categoryName": "Olympic Games", "results": [
        {"place": "3.", "discipline": "High Jump", "competition": "The XXXII Olympic Games",
         "venue": "National Stadium, Tokyo (JPN)", "mark": "2.37", "date": "01 AUG 2021"}]}],
    "pb": {"results": [{"discipline": "High Jump", "mark": "2.37=", "date": "01 AUG 2021", "indoor": False,
                        "venue": "National Stadium, Tokyo (JPN)", "notLegal": False}]},
    "progression": [{"discipline": "High Jump", "indoor": False, "results": [
        {"season": "2021", "mark": "2.37", "date": "01 AUG 2021", "venue": "Tokyo (JPN)", "competition": "Olympic Games"},
        {"season": "2025", "mark": "2.24", "date": "30 JAN 2025", "venue": "Minsk (BLR) (i)", "competition": "Minsk Winter Meeting"}]}],
    "years": {"2025": [{"discipline": "High Jump", "indoor": None, "results": [
        {"date": "30 JAN 2025", "competition": "Minsk Winter Meeting", "venue": "RTSOP Arena, Minsk (BLR) (i)",
         "race": "F", "place": "1.", "mark": "2.24", "notLegal": False}]}]},
}


def test_discipline_names():
    assert discipline_code("High Jump", False) == ("high-jump", "")
    assert discipline_code("400 Metres", True) == ("run-400-sh", "")
    assert discipline_code("3000 Metres Steeplechase", True) == ("steeple-3000-sh", "")     # с/п в манеже — свой вид
    assert discipline_code("10,000 Metres Race Walk", False) == ("walk-10000", "")           # стадион
    assert discipline_code("10 Kilometres Race Walk", False) == ("walk-10km", "")            # шоссе
    assert discipline_code("3000 Metres Race Walk Short Track", False) == ("walk-3000-sh", "")
    assert discipline_code("Shot Put (5kg)", False) == ("shot-put", "ядро 5 кг")
    assert discipline_code("Javelin Throw (old)", False) == ("javelin-old", "")       # отдельный вид, без очков WA
    assert discipline_code("110 Metres Hurdles (99.0cm)", False)[0] == "hurdles-110"
    assert discipline_code("20 Kilometres Race Walk", False) == ("walk-20km", "")
    assert discipline_code("4x400 Metres Relay Short Track", True) == ("relay-4x400-sh", "")
    assert discipline_code("Half Marathon", False) == ("half-marathon", "")
    assert discipline_code("10 Kilometres Road", False) == ("road-10km", "")
    assert discipline_code("Decathlon U20", False) == ("combined-10", "U20")
    assert discipline_code("Heptathlon U18 Short Track", True) == ("combined-7-sh", "U18")
    assert discipline_code("50 Metres", True) == ("run-50", "")
    assert discipline_code("400m hurdles (84.0cm)", False) == ("hurdles-400", "барьеры 84 см")


def test_import_profile(db, client):
    a = Athlete.objects.create(last_name="Недосеков", first_name="Максим", sex="M", birth_date=date(1998, 1, 21),
                               region=Region.objects.get(name="Витебская"))
    load([{"file": "x.pdf", "comp": "Минская зима", "date": "2025-01-30", "code": "high-jump", "sex": "M", "round": "",
           "header": "Высота", "last": "Недосеков", "first": "Максим", "dob": "1998-01-21", "result": "2.20",
           "value": 2.2, "wind": "", "place": 1}])
    report = import_profile(a, DATA)
    assert report.stats["достижений"] == 1 and a.achievements.get().category == "Олимпийские игры"
    assert report.stats["добавлено результатов WA"] == 2            # 2.37 (2021) и 2.24 (2025); ЛР 2.37 = тот же старт
    assert any("2.20" in d[1] and "2.24" in d[2] for d in report.differences)      # у нас 2.20 в тот же день
    a.refresh_from_db()
    assert a.wa_url.endswith("14650634") and a.last_name_lat == "Nedasekau"
    page = client.get(reverse("athletes:detail", args=[a.pk])).content.decode()
    assert "Достижения" in page and "Бронзовый призёр Олимпийских игр" in page and "профиль World Athletics" in page
    assert a.personalbests.get(discipline__code="high-jump").result == "2.37"


def test_title_without_date_shown(db, client):
    from apps.athletes.models import Achievement
    a = Athlete.objects.create(last_name="Тихон", first_name="Иван", sex="M", birth_date=date(1976, 7, 24),
                               region=Region.objects.get(name="Гродненская"))
    Achievement.objects.create(athlete=a, category="Чемпионат мира", competition="2 раза", discipline_name="Метание молота",
                               place="1")
    page = client.get(reverse("athletes:detail", args=[a.pk])).content.decode()
    assert "Чемпион мира" in page and "2×" in page and "Достижения" in page


def test_medals_only_podium():
    from types import SimpleNamespace as N
    from apps.athletes.services.medals import medals
    rows = [N(category="Чемпионат мира", place="1", date=date(2003, 8, 25), competition=""),
            N(category="Чемпионат мира", place="1", date=date(2007, 8, 27), competition=""),
            N(category="Олимпийские игры", place="2", date=date(2016, 8, 19), competition=""),
            N(category="Финал World Athletics", place="1", date=date(2007, 9, 23), competition=""),
            N(category="Чемпионат мира U20", place="3", date=date(1994, 7, 20), competition=""),
            N(category="Чемпионат Европы", place="2", date=date(2016, 7, 10), competition=""),
            N(category="Олимпийские игры", place="4", date=date(2000, 9, 24), competition=""),
            N(category="Чемпионат Европы", place="6", date=date(2018, 8, 7), competition="")]
    out = medals(rows)
    assert [(m["title"], m["count"], m["years"]) for m in out] == [
        ("Серебряный призёр Олимпийских игр", 1, "2016"), ("Чемпион мира", 2, "2003, 2007"),
        ("Серебряный призёр чемпионата Европы", 1, "2016"), ("Бронзовый призёр чемпионата мира U20", 1, "1994")]


def test_medals_order_by_competition():
    """ОИ, ЧМ, ЧЕ, ЧМ U20, ЧМ U18, ЧЕ U23, ЧЕ U20, ЧЕ U18, ЮОИ, ЧРБ, ЧРБ в помещении; внутри — золото, серебро, бронза."""
    from types import SimpleNamespace as N
    from apps.athletes.services.medals import medals
    rows = [N(category=c, place=p, date=date(2018, 1, 1), competition="") for c, p in [
        ("Чемпионат Беларуси в помещении", "1"), ("Юношеские Олимпийские игры", "1"), ("Чемпионат Европы U18", "2"),
        ("Чемпионат Европы U20", "1"), ("Чемпионат Европы U23", "1"), ("Чемпионат мира U18", "2"),
        ("Чемпионат мира U20", "1"), ("Чемпионат Европы в помещении", "1"), ("Чемпионат Европы", "3"),
        ("Чемпионат Европы", "1"), ("Чемпионат мира в помещении", "2"), ("Чемпионат мира", "1"),
        ("Олимпийские игры", "2"), ("Чемпионат Беларуси", "2"), ("Чемпионат Беларуси", "1")]]
    assert [m["title"] for m in medals(rows)] == [
        "Серебряный призёр Олимпийских игр", "Чемпион мира", "Серебряный призёр чемпионата мира в помещении",
        "Чемпион Европы", "Бронзовый призёр чемпионата Европы", "Чемпион Европы в помещении", "Чемпион мира U20",
        "Серебряный призёр чемпионата мира U18", "Чемпион Европы U23", "Чемпион Европы U20",
        "Серебряный призёр чемпионата Европы U18", "Чемпион Юношеских Олимпийских игр", "Чемпион Беларуси",
        "Серебряный призёр чемпионата Беларуси", "Чемпион Беларуси в помещении"]


def test_national_titles(db, client):
    from apps.athletes.services.national_titles import rebuild_national_titles
    a = Athlete.objects.create(last_name="Тихон", first_name="Иван", sex="M", birth_date=date(1976, 7, 24),
                               region=Region.objects.get(name="Гродненская"))
    base = {"file": "x.pdf", "code": "hammer", "sex": "M", "header": "Молот", "last": "Тихон", "first": "Иван",
            "dob": "1976-07-24", "wind": "", "round": ""}
    load([dict(base, comp="Открытый чемпионат РБ", date="2012-07-10", result="80.00", value=80.0, place=1),
          dict(base, comp="Открытый чемпионат РБ", date="2013-07-10", result="79.00", value=79.0, place=1),
          dict(base, comp="Открытый чемпионат РБ в помещении", date="2014-02-10", result="70.00", value=70.0, place=2),
          dict(base, comp="Первенство РБ среди юниоров", date="2015-07-10", result="75.00", value=75.0, place=1),
          dict(base, comp="Открытый чемпионат РБ", date="2016-07-10", result="74.00", value=74.0, place=4)])
    assert rebuild_national_titles() == 3
    page = client.get(reverse("athletes:detail", args=[a.pk])).content.decode()
    assert "Чемпион Беларуси" in page and "2012, 2013" in page and "Серебряный призёр чемпионата Беларуси в помещении" in page


def test_top_results(db, client):
    a = Athlete.objects.create(last_name="Тихон", first_name="Иван", sex="M", birth_date=date(1976, 7, 24),
                               region=Region.objects.get(name="Гродненская"))
    kid = Athlete.objects.create(last_name="Малыш", first_name="Петя", sex="M", birth_date=date(2015, 1, 1),
                                 region=Region.objects.get(name="Гродненская"))
    base = {"file": "x.pdf", "comp": "Кубок", "sex": "M", "wind": "", "round": "", "place": 1}
    rows = [dict(base, code="hammer", header="Молот", last="Тихон", first="Иван", dob="1976-07-24",
                 date=f"20{10 + i}-07-10", result=f"{70 + i}.00", value=70.0 + i) for i in range(12)]
    rows += [dict(base, code="shot-put", header="Ядро", last="Малыш", first="Петя", dob="2015-01-01",
                  date=f"2025-0{m}-10", result=f"9.{m}0", value=9 + m / 10) for m in range(1, 4)]
    load(rows)
    page = client.get(reverse("athletes:detail", args=[a.pk])).content.decode()
    top = page.split("Топ-10")[1].split("</table>")[0]
    assert "Топ-10 результатов" in page and "81.00" in top and "70.00" not in top
    page = client.get(reverse("athletes:detail", args=[kid.pk])).content.decode()
    top = page.split("Топ-10 результатов")[1]
    assert "Очков WA пока нет" in top and top.index("9.30") < top.index("9.10")


def test_analytics_tab(db, client):
    a = Athlete.objects.create(last_name="Тихон", first_name="Иван", sex="M", birth_date=date(1976, 7, 24),
                               region=Region.objects.get(name="Гродненская"))
    base = {"file": "x.pdf", "comp": "Кубок", "sex": "M", "wind": "", "round": "", "code": "hammer", "header": "Молот",
            "last": "Тихон", "first": "Иван", "dob": "1976-07-24"}
    load([dict(base, date=f"20{10 + i}-07-10", result=f"{70 + i}.00", value=70.0 + i, place=1 if i % 2 else 2) for i in range(5)])
    page = client.get(reverse("athletes:detail", args=[a.pk])).content.decode()
    assert 'data-pane="analytics"' in page and "Результаты по уровням" in page and "Старты по сезонам" in page
    import json, re
    data = json.loads(re.search(r'id="analytics-data" type="application/json">(.*?)</script>', page).group(1))
    assert data["disciplines"][0]["code"] == "hammer" and len(data["disciplines"][0]["res"]) == 5
    assert data["seasons"][0] == {"year": 2010, "starts": 1, "wins": 0, "podiums": 1}


def test_pb_sorted_by_wa_points(db, client):
    a = Athlete.objects.create(last_name="Тихон", first_name="Иван", sex="M", birth_date=date(1976, 7, 24),
                               region=Region.objects.get(name="Гродненская"))
    base = {"file": "x.pdf", "comp": "Кубок", "sex": "M", "wind": "", "round": "", "place": 1, "date": "2012-07-10",
            "last": "Тихон", "first": "Иван", "dob": "1976-07-24"}
    load([dict(base, code="shot-put", header="Ядро", result="15.00", value=15.0),
          dict(base, code="hammer", header="Молот", result="80.00", value=80.0),
          dict(base, code="javelin", header="Копьё", result="60.00", value=60.0),
          dict(base, code="discus", header="Диск", result="50.00", value=50.0)])
    from apps.athletes.services.protocol_results import rebuild_bests
    rebuild_bests(athlete_ids=[a.pk])
    a.personalbests.filter(discipline__code__in=["javelin", "discus"]).update(implement="облегчённый")   # очков нет
    page = client.get(reverse("athletes:detail", args=[a.pk])).content.decode()
    pb = page.split("Личные рекорды (PB)")[1].split("</table>")[0]
    order = [pb.index(x) for x in ("Метание молота", "Толкание ядра", "Метание диска", "Метание копья")]
    assert order == sorted(order)


def test_medal_year_from_competition_when_date_unknown():
    from types import SimpleNamespace

    from apps.athletes.services.medals import medals

    a = SimpleNamespace(place="1", category="Чемпионат мира", competition="Чемпионат мира 1991, Токио", date=None)
    assert medals([a])[0]["years"] == "1991"


def test_old_javelin_separate_personal_best_without_points(db):
    """Старое копьё — отдельный ЛР (как «Javelin Throw (old)» в WA), очков WA нет; новое копьё — свой ЛР с очками."""
    from apps.athletes.models import PersonalBest, ProtocolResult
    from apps.athletes.services.protocol_results import rebuild_bests
    from apps.athletes.services.wa_points import best_points
    from apps.competitions.models import Discipline
    a = Athlete.objects.create(last_name="Шиколенко", first_name="Наталья", sex="F", birth_date=date(1964, 8, 1),
                               region=Region.objects.get(name="Минская"))
    old, new = Discipline.objects.get(code="javelin-old"), Discipline.objects.get(code="javelin")
    ProtocolResult.objects.create(athlete=a, discipline=old, result="71.40", value=71.4, date=date(1994, 6, 5),
                                  competition="Sevilla", source="WA")
    ProtocolResult.objects.create(athlete=a, discipline=new, result="58.65", value=58.65, date=date(1999, 6, 6),
                                  competition="Stuttgart", source="WA")
    rebuild_bests(athlete_ids=[a.pk])
    pb_old, pb_new = PersonalBest.objects.get(athlete=a, discipline=old), PersonalBest.objects.get(athlete=a, discipline=new)
    assert pb_old.result == "71.40" and best_points(pb_old, a) is None
    assert pb_new.result == "58.65" and best_points(pb_new, a)


def test_achievements_tab_and_season_results(db, client):
    from datetime import date
    from decimal import Decimal

    from apps.accounts.models import Region
    from apps.athletes.models import Athlete, ProtocolResult
    from apps.competitions.models import Discipline

    a = Athlete.objects.create(last_name="Тестов", first_name="Тест", sex="M", birth_date=date(2000, 1, 1),
                               region=Region.objects.get(name="Брестская"))
    for day, res in ((date(2026, 2, 1), "5.70"), (date(2026, 7, 22), "5.60"), (date(2025, 6, 1), "5.50")):
        ProtocolResult.objects.create(athlete=a, discipline=Discipline.objects.get(code="pole-vault"), result=res,
                                      value=Decimal(res), date=day, competition="Старт")
    page = client.get(reverse("athletes:detail", args=[a.pk]))
    assert 'data-tab="achievements"' not in page.content.decode()          # медалей нет — вкладки нет
    data = page.context["analytics"]["by_season"]
    assert data[0]["code"] == "pole-vault" and [r[0] for r in data[0]["res"]] == ["2025-06-01", "2026-02-01", "2026-07-22"]
    assert 'id="ss-chart"' in page.content.decode()
    assert data[0]["res"][0][7:] == ["", 0]          # ветра и места нет — пустые поля для подсказки


def test_national_title_category_belarus_name():
    """Зал 2019, 2020, 2023 назывался «Открытый чемпионат Беларуси … в помещении» — это тоже чемпионат РБ."""
    import datetime

    from apps.athletes.services.national_titles import category

    day = datetime.date(2023, 2, 18)
    name = 'Открытый Чемпионат Беларуси по легкой атлетике в помещении на призы газеты "Спортивная панорама"'
    assert category(name, day, None) == "Чемпионат Беларуси в помещении"
    assert category("Открытый чемпионат Республики Беларусь по легкой атлетике", day, None) == "Чемпионат Беларуси"
    assert category("Первенство Беларуси", day, None) is None
    assert category("Чемпионат Беларуси среди ветеранов", day, None) is None
