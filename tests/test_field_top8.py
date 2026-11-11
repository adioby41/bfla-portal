"""Длина, тройной, метания: 8 лучших после трёх попыток и обратный порядок попыток 4-6 (WA TR 25.6)."""

from decimal import Decimal as D

from django.urls import reverse

from apps.protocols.models import HeatEntry
from apps.protocols.services.results import final_eight
from tests.test_start_lists import comp  # noqa: F401


def test_final_eight_order_ties_and_no_mark():
    marks = {n: [D(f"6.{n:02d}"), None, D("5.00")] for n in range(1, 11)}     # 10 человек, лучший у №10
    order = final_eight(list(marks.items()))
    assert order == [3, 4, 5, 6, 7, 8, 9, 10]                                  # худший из восьми первым
    assert final_eight([(1, [D("6.00"), None])]) is None                       # три попытки ещё не у всех
    marks[2] = [D("6.03"), None, D("5.00")]                                    # полное равенство на 8-м месте
    assert sorted(final_eight(list(marks.items()))) == [2, 3, 4, 5, 6, 7, 8, 9, 10]
    assert final_eight([(1, [None, None, None]), (2, [D("6.00"), None, None])]) == [2]


def test_results_page_shows_block_after_three_attempts(admin_client, comp):
    admin_client.post(reverse("protocols:build", args=[comp.pk]))
    lj = comp.events.get(discipline__code="long-jump")
    items = list(HeatEntry.objects.filter(heat__event=lj).order_by("position"))
    url = reverse("protocols:results", args=[lj.pk])
    data = {}
    for n, i in enumerate(items):
        data.update({f"m-{i.pk}-1": f"6.{10 + n}", f"m-{i.pk}-2": "X"})
    assert "После трёх попыток" not in admin_client.post(url, data, follow=True).content.decode()
    for i in items:
        data[f"m-{i.pk}-3"] = "-"
    page = admin_client.post(url, data, follow=True).content.decode()
    assert "После трёх попыток" in page and "порядок обратный местам" in page
