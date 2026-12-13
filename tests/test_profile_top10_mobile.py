"""Топ-10 в профиле: на телефоне дата и соревнование под видом, колонка «Ветер» только если ветер есть."""

from datetime import date
from decimal import Decimal

from django.urls import reverse

from apps.accounts.models import Region
from apps.athletes.models import Athlete, PersonalBest, ProtocolResult
from apps.competitions.models import Discipline


def _page(client, wind=None):
    a = Athlete.objects.create(last_name="Тестов", first_name="Тест", sex="M", birth_date=date(1998, 1, 1),
                               region=Region.objects.get(name="Брестская"))
    hj = Discipline.objects.get(code="high-jump")
    PersonalBest.objects.create(athlete=a, discipline=hj, result="2.20", value=Decimal("2.20"), date=date(2026, 7, 1))
    ProtocolResult.objects.create(athlete=a, discipline=hj, result="2.20", value=Decimal("2.20"), wind=wind,
                                  date=date(2026, 7, 1), competition="Кубок Минска")
    return client.get(reverse("athletes:detail", args=[a.pk])).content.decode()


def test_top10_compact_and_no_empty_wind(db, client):
    page = _page(client)
    top = page[page.index("Топ-10 результатов"):]
    top = top[:top.index("</table>")]
    assert 'class="top-sub' in top and "01.07.2026</span> · Кубок Минска" in top
    assert "<th>Ветер</th>" not in top


def test_top10_wind_column_when_wind(db, client):
    page = _page(client, wind=Decimal("1.2"))
    top = page[page.index("Топ-10 результатов"):]
    assert "<th>Ветер</th>" in top[:top.index("</table>")]
