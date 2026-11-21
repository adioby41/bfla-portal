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
    assert best_points(pb(youth, "hurdles-110", "14.20", "14.20"), youth) is None                               # юношеские барьеры
    assert best_points(pb(adult, "shot-put", "18.00", "18.00"), adult) > 0
    assert best_points(pb(youth, "shot-put", "18.00", "18.00"), youth) is None                                  # 5 кг по возрасту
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
