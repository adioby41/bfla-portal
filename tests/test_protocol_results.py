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


def test_merge_keeps_one_copy_of_same_result(db):
    a, b = mk(), mk(dob=date(2010, 9, 21))
    load([rec(), rec(dob="2010-09-21"), rec(dob="2010-09-21", code="run-60", result="8.10", value=8.1)])
    merge.merge(a, b, typo=True)
    assert a.protocol_results.count() == 2
