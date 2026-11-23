from datetime import date

from apps.accounts.models import Region
from apps.athletes.models import ArchiveCompetition, Athlete, ProtocolResult
from apps.athletes.services.archive_competitions import build, level_of
from apps.athletes.services.protocol_results import load


def test_level_of():
    L = ArchiveCompetition.Level
    assert level_of("Открытый чемпионат Республики Беларусь") == L.NATIONAL
    assert level_of('Международные соревнования "Призы олимпийских чемпионов"') == L.INTERNATIONAL
    assert level_of("Открытый чемпионат Брестской области на призы олимпийской чемпионки Ю. Нестеренко") == L.REGIONAL
    assert level_of("Республиканский турнир, открытый чемпионат Брестской области") == L.NATIONAL
    assert level_of("Открытый чемпионат г. Минска в помещении") == L.CITY
    assert level_of("Спартакиада ДЮСШ", "2024__декабрь__Брестская 10-11.pdf") == L.REGIONAL


def test_build_groups_pdf_and_excel(db):
    Athlete.objects.create(last_name="Тихон", first_name="Иван", sex="M", birth_date=date(1976, 7, 24),
                           region=Region.objects.get(name="Гродненская"))
    base = {"comp": "Открытый чемпионат РБ в помещении", "sex": "M", "wind": "", "round": "", "place": 1,
            "last": "Тихон", "first": "Иван", "dob": "1976-07-24", "code": "shot-put", "header": "Ядро"}
    load([dict(base, file="a.pdf", date="2012-02-10", result="18.00", value=18.0),
          dict(base, file="a.xls", date="2012-02-11", result="18.50", value=18.5),
          dict(base, file="b.pdf", comp="Кубок области", date="2012-06-10", result="19.00", value=19.0)])
    stats = build({"a.pdf": {"city": "Гомель", "indoor": True}})
    assert stats["соревнований"] == 2
    c = ArchiveCompetition.objects.get(name="Открытый чемпионат РБ в помещении")
    assert (c.city, c.indoor, c.level, c.results, c.start_date, c.end_date) == (
        "Гомель", True, "national", 2, date(2012, 2, 10), date(2012, 2, 11))
    assert ProtocolResult.objects.filter(archive_competition=c).count() == 2
    c.level, c.edited = "intl", True
    c.save()
    build()
    c.refresh_from_db()
    assert c.level == "intl" and c.city == "Гомель"                 # ручная правка сохраняется


def test_city_level_by_city_name():
    assert level_of("Открытый чемпионат Бреста памяти героя Советского Союза П.М. Гаврилова") == ArchiveCompetition.Level.CITY
