"""Карточки без результатов скрыты публично до первого результата; спортсмены из WA видны всегда."""

from datetime import date

from django.urls import reverse

from apps.accounts.models import Region
from apps.athletes.models import Athlete, ProtocolResult
from apps.competitions.models import Discipline


def mk(last, **kw):
    region = Region.objects.filter(name="Брестская").first() or Region.objects.create(name="Брестская")
    return Athlete.objects.create(last_name=last, first_name="Анна", sex="F", birth_date=date(2014, 1, 1),
                                  region=region, **kw)


def test_hidden_until_first_result(db, client, admin_client):
    empty, wa = mk("Пустая"), mk("Историческая", wa_url="https://worldathletics.org/athletes/ussr/x-1")
    done = mk("Срезультатом")
    ProtocolResult.objects.create(athlete=done, discipline=Discipline.objects.get(code="long-jump"), result="4.10",
                                  value="4.10", date=date(2026, 5, 1), competition="Первенство")
    html = client.get(reverse("athletes:registry")).content.decode()
    assert "Срезультатом" in html and "Историческая" in html and "Пустая" not in html
    assert client.get(reverse("athletes:detail", args=[empty.pk])).status_code == 404
    assert client.get(reverse("athletes:detail", args=[wa.pk])).status_code == 200
    # федерация видит всех
    assert "Пустая" in admin_client.get(reverse("athletes:registry")).content.decode()
    assert admin_client.get(reverse("athletes:detail", args=[empty.pk])).status_code == 200
