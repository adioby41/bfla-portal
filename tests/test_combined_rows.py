"""Многоборья в результатах карточки: одна строка на старт, виды вложены под суммой."""

from datetime import date
from decimal import Decimal
from types import SimpleNamespace as NS

from django.urls import reverse

from apps.accounts.models import Region
from apps.athletes.models import Athlete, ProtocolResult
from apps.athletes.services.combined_rows import CombinedRow, group_combined
from apps.competitions.models import Discipline

GROUPS = {"combined-10": "combined", "combined-5": "combined", "combined-7-sh": "combined"}


_pk = iter(range(1, 10**6))


def res(code, day, comp, result="1", order=0):
    d = NS(code=code, group=GROUPS.get(code, "x"), name=code, sort_order=order)
    return NS(discipline=d, date=day, competition=comp, result=result, place=None, pk=next(_pk))


def test_total_only_stays_one_row_without_parts():
    t = res("combined-10", date(2026, 6, 5), "Belarus Combined Events Cup", "8310")
    out = group_combined([t], "M")
    assert len(out) == 1 and isinstance(out[0], CombinedRow)
    assert out[0].total is t and out[0].parts == [] and out[0].result == "8310"


def test_events_of_named_tournament_grouped_without_total():
    comp = "Открытый республиканский турнир по легкоатлетическим многоборьям"
    rows = [res("hurdles-60", date(2026, 1, 9), comp), res("high-jump", date(2026, 1, 9), comp),
            res("shot-put", date(2026, 1, 9), comp)]
    other = res("hurdles-110", date(2026, 7, 23), "Чемпионат РБ")
    out = group_combined([other] + rows, "M", {"combined-7-sh": "Семиборье шорт-трек"})
    assert out[0] is other
    g = out[1]
    assert g.total is None and g.name == "Многоборье" and len(g.parts) == 3      # по части видов не угадываем
    assert [p.discipline.code for p in g.parts] == ["hurdles-60", "high-jump", "shot-put"]    # порядок протокола


def test_full_program_without_combined_name_is_pentathlon():
    comp = "Республиканская спартакиада школьников"
    rows = [res(c, date(2026, 6, 18 if i < 3 else 19), comp) for i, c in
            enumerate(["hurdles-60", "high-jump", "shot-put", "long-jump", "run-800"])]
    out = group_combined(rows[::-1], "F", {"combined-5": "Пятиборье"})      # в карточке свежие сверху
    assert len(out) == 1 and out[0].name == "Пятиборье" and len(out[0].parts) == 5
    assert out[0].date == date(2026, 6, 18)
    assert [p.discipline.code for p in out[0].parts][:3] == ["hurdles-60", "high-jump", "shot-put"]


def test_ordinary_meet_with_few_events_not_grouped():
    comp = "Спартакиада г. Минска"
    rows = [res("run-60", date(2026, 2, 1), comp), res("long-jump", date(2026, 2, 1), comp)]
    assert group_combined(rows, "M") == rows


def test_total_from_protocol_collects_its_events():
    comp = "Турнир по многоборьям"
    t = res("combined-5", date(2026, 1, 10), comp, "3500")
    parts = [res(c, date(2026, 1, 9), comp) for c in ["hurdles-60", "high-jump", "shot-put", "long-jump"]]
    parts.append(res("run-800", date(2026, 1, 10), comp))
    out = group_combined([t] + parts, "F")
    assert len(out) == 1 and out[0].total is t and len(out[0].parts) == 5


def test_same_competition_name_other_year_is_separate_start():
    comp = "Турнир по многоборьям"
    a = res("combined-5", date(2026, 1, 10), comp, "3500")
    b = res("combined-5", date(2025, 1, 10), comp, "3300")
    assert len(group_combined([a, b], "F")) == 2


def test_profile_shows_combined_row_with_parts(db, client):
    a = Athlete.objects.create(last_name="Тестов", first_name="Тест", sex="M", birth_date=date(2009, 1, 1),
                               region=Region.objects.get(name="Брестская"))
    comp = "Турнир по легкоатлетическим многоборьям"
    for code, result in [("hurdles-60", "8.05"), ("high-jump", "2.11"), ("shot-put", "15.34")]:
        ProtocolResult.objects.create(athlete=a, discipline=Discipline.objects.get(code=code), result=result,
                                      value=Decimal(result), date=date(2026, 1, 9), competition=comp)
    ProtocolResult.objects.create(athlete=a, discipline=Discipline.objects.get(code="combined-10"), result="8310",
                                  value=Decimal(8310), date=date(2026, 6, 5), competition="Combined Events Cup")
    html = client.get(reverse("athletes:detail", args=[a.pk])).content.decode()
    assert "2026 (2)" in html                       # две строки: десятиборье и многоборье Лобанова
    assert 'class="combined-toggle"' in html and "2.11" in html and 'class="combined-part"' in html
    assert "8310" in html
