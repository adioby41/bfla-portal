"""Очки WA у личных рекордов: только там, где таблица WA подходит (взрослые барьеры и снаряды)."""

from datetime import date
from decimal import Decimal

from django.urls import reverse

from apps.accounts.models import Region
from apps.athletes.models import Athlete, PersonalBest
from apps.athletes.services.wa_points import best_points
from apps.competitions.models import Discipline
from apps.scoring.services import wa


def mk(born, sex="M"):
    return Athlete.objects.create(last_name="Тестов", first_name="Тест", sex=sex, birth_date=born,
                                  region=Region.objects.get(name="Брестская"))


def pb(a, code, result, value, day=date(2026, 6, 1), implement="", wind=None):
    return PersonalBest.objects.create(athlete=a, discipline=Discipline.objects.get(code=code), result=result,
                                       value=Decimal(value), date=day, implement=implement, wind=wind)


def test_points_only_where_table_fits(db):
    adult, youth = mk(date(1998, 1, 1)), mk(date(2009, 1, 1))
    assert best_points(pb(adult, "run-100", "10.40", "10.40"), adult) == wa.points("M", "run-100", "10.40")
    assert best_points(pb(youth, "run-100", "10.80", "10.80"), youth) == wa.points("M", "run-100", "10.80")   # бег: всегда
    assert best_points(pb(youth, "long-jump", "7.10", "7.10"), youth) > 0                                       # прыжки: всегда
    assert best_points(pb(adult, "hurdles-110", "14.20", "14.20"), adult) > 0
    assert best_points(pb(youth, "hurdles-110", "14.20", "14.20", implement="барьеры U18"), youth) is None      # юношеские барьеры
    assert best_points(pb(youth, "hammer", "60.00", "60.00"), youth) > 0          # юниор со взрослым снарядом (взрослая секция)
    assert best_points(pb(adult, "shot-put", "18.00", "18.00"), adult) > 0
    assert best_points(pb(youth, "shot-put", "18.00", "18.00", implement="ядро 5 кг (U18)"), youth) is None     # 5 кг
    assert best_points(pb(adult, "discus", "50.00", "50.00", implement="диск 1,75 кг (U20)"), adult) is None
    assert best_points(pb(youth, "steeple-2000", "6:00.00", "360"), youth) is None
    assert best_points(pb(adult, "run-200", "20.90", "20.90", wind=Decimal("2.5")), adult) is None             # попутный
    assert best_points(pb(adult, "run-60", "6.8", "6.8"), adult) == wa.points("M", "run-60", "6.8", manual=True)


def test_profile_shows_wa_column_and_best(db, client):
    a = mk(date(1998, 1, 1))
    pb(a, "run-100", "10.40", "10.40")
    pb(a, "shot-put", "15.00", "15.00", implement="ядро 5 кг (U18)")
    page = client.get(reverse("athletes:detail", args=[a.pk])).content.decode()
    assert "Очки WA" in page and f"<b>{wa.points('M', 'run-100', '10.40')}</b>" in page and "Лучшие очки WA" in page


def test_hand_timing_marked_up_to_600m(db, client):
    a = mk(date(2013, 1, 1))
    pb(a, "run-60", "9.4", "9.4")
    pb(a, "run-600", "1:45.3", "105.3")
    pb(a, "run-800", "2:30.1", "150.1")                    # 800 м: десятые — не признак ручного
    pb(a, "run-200", "28.45", "28.45")
    page = client.get(reverse("athletes:detail", args=[a.pk])).content.decode()
    assert "9.4h" in page and "1:45.3h" in page and "2:30.1h" not in page and "28.45h" not in page
    assert "h — ручной хронометраж" in page


def test_main_disciplines_by_wa_points(db):
    from apps.athletes.services.wa_points import main_disciplines, update_main_disciplines

    sprinter = mk(date(1998, 1, 1))
    pb(sprinter, "run-100", "10.30", "10.30")
    pb(sprinter, "run-200-sh", "20.90", "20.90")                 # близко по очкам: тоже основной (стадионный 200 м)
    pb(sprinter, "long-jump", "6.00", "6.00")                   # далеко
    codes = [d.code for d in main_disciplines(sprinter)]
    assert codes[0] in ("run-100", "run-200") and set(codes) == {"run-100", "run-200"}
    dec = mk(date(1997, 1, 1))
    pb(dec, "combined-10", "8310", "8310")
    pb(dec, "hurdles-110", "14.22", "14.22")
    assert [d.code for d in main_disciplines(dec)][0] == "combined-10"
    kid = mk(date(2013, 1, 1))
    pb(kid, "shot-put", "12.00", "12.00", implement="ядро 3 кг (U14)")
    kid.main_disciplines.set([Discipline.objects.get(code="shot-put")])
    stats = update_main_disciplines([sprinter, dec, kid])
    assert stats["нет очков WA: без изменений"] == 1 and set(sprinter.main_disciplines.values_list("code", flat=True)) == {"run-100", "run-200"}


def test_sb_chart_for_main_discipline(db, client):
    from apps.athletes.models import SeasonBest
    a = mk(date(1998, 1, 1))
    a.main_disciplines.set([Discipline.objects.get(code="run-100")])
    for y, v in ((2023, "10.60"), (2024, "10.45"), (2025, "10.38")):
        SeasonBest.objects.create(athlete=a, discipline=Discipline.objects.get(code="run-100"), result=v, value=Decimal(v),
                                  date=date(y, 6, 1))
    page = client.get(reverse("athletes:detail", args=[a.pk])).content.decode()
    assert 'id="sb-chart-data"' in page and '"lower": true' in page and "sbc-1" in page


def test_main_disciplines_follow_what_athlete_does(db):
    """Метатель с юношескими снарядами (очков WA нет) и двумя прыжками в длину: основные — копьё и ядро."""
    from apps.athletes.models import ProtocolResult
    from apps.athletes.services.wa_points import main_disciplines

    a = mk(date(2010, 1, 1))
    lj = pb(a, "long-jump", "5.31", "5.31")
    def res(code, value, day, implement=""):
        ProtocolResult.objects.create(athlete=a, discipline=Discipline.objects.get(code=code), result=value,
                                      value=Decimal(value), date=day, competition="Старт", implement=implement)
    for i in range(8):
        res("javelin", f"5{i}.00", date(2026, 3 + i, 1), "копьё 700 г (U18)")
    for i in range(5):
        res("shot-put", f"1{i}.00", date(2026, 3 + i, 2), "ядро 5 кг (U18)")
    res("long-jump", "5.31", date(2026, 1, 8))
    res("long-jump", "5.18", date(2026, 1, 20))
    assert [d.code for d in main_disciplines(a)] == ["javelin", "shot-put"]
    assert lj  # ЛР в длину остаётся, просто вид не основной


def test_sb_chart_points_carry_tooltip_details(db):
    """Подсказка графика SB: дата, соревнование, ветер и место (место — из результата протокола)."""
    from apps.athletes.models import ProtocolResult, SeasonBest
    from apps.athletes.views import _sb_chart
    a = mk(date(1998, 1, 1))
    run = Discipline.objects.get(code="run-100")
    a.main_disciplines.set([run])
    for y, v in ((2024, "10.45"), (2025, "10.38")):
        SeasonBest.objects.create(athlete=a, discipline=run, result=v, value=Decimal(v), date=date(y, 6, 1),
                                  competition="Кубок", wind=Decimal("1.5"))
    res = [ProtocolResult.objects.create(athlete=a, discipline=run, result="10.38", value=Decimal("10.38"),
                                         date=date(2025, 6, 1), competition="Кубок", place=2)]
    p = _sb_chart(a, list(a.seasonbests.select_related("discipline")), res)[0]["lines"][0]["points"]
    assert p[1] == {"x": 2025, "y": 10.38, "r": "10.38", "d": "2025-06-01", "c": "Кубок", "w": "+1.5", "p": 2}
    assert p[0]["p"] is None
