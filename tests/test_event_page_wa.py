"""Страница вида и «Программа» как у WA (Дима 14.12.2026): ссылки Старт/Результат, протоколы, стартовый список."""

from django.urls import reverse

from apps.protocols.services import published
from tests.test_results_protocol_v2 import _results
from tests.test_start_lists import comp  # noqa: F401


def test_program_links_and_event_page(db, admin_client, client, comp, settings):
    settings.PROTOCOL_PDF_BACKGROUND = False
    comp.published = True
    comp.save()
    program = reverse("competitions:detail", args=[comp.pk])
    run = _results(admin_client, comp, confirm=False)
    page = reverse("competitions:event", args=[comp.pk, run.pk])
    html = client.get(program, {"tab": "program"}).content.decode()
    assert "По дням" in html and f"{page}#start" not in html                    # старт не опубликован
    assert client.get(page).status_code == 200
    admin_client.post(reverse("protocols:publish_start", args=[comp.pk]))
    html = client.get(program, {"tab": "program"}).content.decode()
    assert f"{page}#start" in html and f"{page}#result" not in html
    ev = client.get(page).content.decode()
    assert "Стартовый список" in ev and "Стартовый протокол" in ev and 'id="result"' not in ev
    admin_client.post(reverse("protocols:confirm", args=[run.pk]))
    comp.refresh_from_db()
    published.build_competition(comp)
    html = client.get(program, {"tab": "program", "view": "disc"}).content.decode()
    assert f"{page}#result" in html and f"{page}#start" not in html   # с результатом вид уходит из стартовых
    ev = client.get(page).content.decode()
    assert 'id="result"' in ev and "Итоговый протокол" in ev and "✓ официальный" in ev
    results = client.get(program, {"tab": "results"}).content.decode()
    assert page in results


def test_event_page_of_unpublished_competition_is_404(db, client, comp):
    comp.published = False
    comp.save()
    run = comp.events.first()
    assert client.get(reverse("competitions:event", args=[comp.pk, run.pk])).status_code == 404
