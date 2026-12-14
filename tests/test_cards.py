"""Карточки YC/YRC/RC (TR7.1, TR16.5): ввод секретарём, отметка в итоговом, «YC» у фамилии в следующих стартовых."""

from decimal import Decimal as D

from django.urls import reverse

from apps.protocols.models import Heat, HeatEntry
from apps.protocols.services import result_doc, results_apply
from tests.test_rounds import html_protocols  # noqa: F401
from tests.test_start_lists import comp  # noqa: F401


def test_card_entered_shown_in_results_and_next_round_start(db, admin_client, comp):
    admin_client.post(reverse("protocols:build", args=[comp.pk]))
    event = comp.events.get(discipline__code="run-60")
    admin_client.post(reverse("protocols:toggle_rounds", args=[event.pk]))
    items = list(HeatEntry.objects.filter(heat__event=event).order_by("pk"))
    first = items[0]
    admin_client.post(reverse("protocols:results", args=[event.pk]),
                      {f"time-{first.pk}": "6.90", f"card-{first.pk}": "YC", f"crule-{first.pk}": "TR16.5"})
    first.refresh_from_db()
    assert (first.card, first.card_rule) == ("YC", "TR16.5")
    # мусор в поле карточки не пишется, пункт без карточки не хранится
    admin_client.post(reverse("protocols:results", args=[event.pk]),
                      {f"time-{items[1].pk}": "7.00", f"card-{items[1].pk}": "XX", f"crule-{items[1].pk}": "TR1"})
    items[1].refresh_from_db()
    assert (items[1].card, items[1].card_rule) == ("", "")

    assert 'class="crd yc">YC<' in str(result_doc.card_mark(first)) and "TR16.5" in str(result_doc.card_mark(first))
    results = admin_client.get(reverse("protocols:event_results_pdf", args=[event.pk])).content.decode()
    assert 'class="crd yc"' in results and "жёлтая карточка" in results

    for n, item in enumerate(HeatEntry.objects.filter(heat__event=event)):
        item.result_value = D("8") + D(n) / 10
        item.save()
    results_apply.recompute_event(event)
    admin_client.post(reverse("protocols:next_round", args=[event.pk]), {"round": 3, "by_place": 3, "by_time": 0})
    final = event.heats.get(round=Heat.Round.FINAL)
    finalist = final.entries.first().athlete_id
    HeatEntry.objects.filter(heat__event=event).exclude(heat=final).update(card="")
    HeatEntry.objects.filter(heat__event=event, athlete_id=finalist).exclude(heat=final).update(card="YC")
    start = admin_client.get(reverse("protocols:event_pdf", args=[event.pk])).content.decode()
    assert '<span class="crd yc">YC</span>' in start


def test_no_card_legend_without_cards(db, admin_client, comp):
    admin_client.post(reverse("protocols:build", args=[comp.pk]))
    event = comp.events.get(discipline__code="run-60")
    results = admin_client.get(reverse("protocols:event_results_pdf", args=[event.pk])).content.decode()
    assert "жёлтая карточка" not in results
