"""Топ-10 по очкам WA на взрослых стартах."""

from decimal import Decimal as D

from django.urls import reverse
from django.utils import timezone

from apps.protocols.models import HeatEntry
from apps.scoring.services import wa_top
from tests.test_start_lists import comp  # noqa: F401


def test_top10_appears_after_first_adult_result_and_refreshes_online(admin_client, client, comp):
    admin_client.post(reverse("protocols:build", args=[comp.pk]))
    assert wa_top.top10(comp)["done"] is False
    comp.events.update(results_official_at=timezone.now())   # публике видны только утверждённые виды
    page = client.get(reverse("competitions:detail", args=[comp.pk]) + "?tab=results").content.decode()
    assert "Топ-10" not in page

    run60 = comp.events.get(discipline__code="run-60")
    lj = comp.events.get(discipline__code="long-jump")
    sprint = HeatEntry.objects.filter(heat__event=run60).order_by("id")[0]
    sprint.result_value, sprint.result = D("6.800"), "6.80"
    sprint.save()
    assert wa_top.top10(comp)["done"] is True             # блок появляется уже по одному виду
    assert len(wa_top.top10(comp)["men"]) == 1
    jumper = HeatEntry.objects.filter(heat__event=lj).order_by("id")[0]
    jumper.result_value, jumper.result = D("7.50"), "7.50"
    jumper.save()

    data = wa_top.top10(comp)
    assert data["done"] is True and len(data["men"]) == 2 and data["women"] == []
    assert data["men"][0].points >= data["men"][1].points > 0
    comp.events.update(results_official_at=timezone.now())   # публике видны только утверждённые виды
    page = client.get(reverse("competitions:detail", args=[comp.pk]) + "?tab=results").content.decode()
    assert "Мужчины" in page and "Спринтер" in page
    partial = client.get(reverse("competitions:detail", args=[comp.pk]) + "?tab=results", HTTP_HX_REQUEST="true").content.decode()
    assert "<html" not in partial and "Топ-10" in partial and 'hx-get="?tab=results"' in page
