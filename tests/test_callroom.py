"""Call room: время от начала вида по образцу расписания Чемпионата РБ, правка секретарём, публикация и PDF."""

from datetime import datetime

from django.urls import reverse
from django.utils import timezone

from apps.competitions.services import callroom
from tests.test_start_lists import comp  # noqa: F401


def _timed(comp):
    start = timezone.make_aware(datetime(2026, 5, 29, 12, 0))
    run = comp.events.get(discipline__code="run-60")
    jump = comp.events.get(discipline__code="long-jump")
    run.start_at = jump.start_at = start
    run.save()
    jump.save()
    return run, jump, start


def test_times_follow_sample_pattern(db, comp):
    run, jump, start = _timed(comp)
    row = next(r for r in callroom.rows(comp, [run]))
    # бег: регистрация за 26 минут, окончание +10, выход +13 (образец: 9:10 → 8:44, 8:54, 8:57)
    assert (row["open"].strftime("%H:%M"), row["close"].strftime("%H:%M"), row["exit"].strftime("%H:%M")) == (
        "11:34", "11:44", "11:47")
    assert callroom.rows(comp, [jump])[0]["minutes"] == 40
    run.callroom_open_min = 30
    assert callroom.rows(comp, [run])[0]["open"].strftime("%H:%M") == "11:30"


def test_secretary_edits_publishes_and_public_tile_appears(db, admin_client, client, comp):
    run, jump, start = _timed(comp)
    comp.published = True
    comp.save()
    url = reverse("competitions:callroom_edit", args=[comp.pk])
    assert "Всё верно, опубликовать" in admin_client.get(url).content.decode()
    public = reverse("competitions:detail", args=[comp.pk])
    assert "callroom" not in client.get(public).content.decode()                  # не опубликовано
    assert client.get(reverse("competitions:callroom_pdf", args=[comp.pk])).status_code == 404
    admin_client.post(url, {f"open-{run.pk}": "30", "action": "publish"})
    run.refresh_from_db()
    comp.refresh_from_db()
    assert run.callroom_open_min == 30 and comp.callroom_published_at is not None
    assert "doc-tile callroom" in client.get(public).content.decode()
    pdf = client.get(reverse("competitions:callroom_pdf", args=[comp.pk]))
    assert pdf.status_code == 200
    if pdf["Content-Type"] != "application/pdf":                                  # без WeasyPrint: страница для печати
        assert "CALL ROOM" in pdf.content.decode() and "11:30" in pdf.content.decode()
    admin_client.post(url, {"action": "unpublish"})
    assert client.get(reverse("competitions:callroom_pdf", args=[comp.pk])).status_code == 404
    assert client.post(url, {"action": "publish"}).status_code in (302, 403)


def test_public_callroom_pdf_rendered_once_then_from_cache(db, admin_client, client, comp, monkeypatch):
    """Публика получает PDF call room из кеша: WeasyPrint не запускается на каждое скачивание."""
    from django.core.cache import cache

    from apps.protocols.services import pdf

    _timed(comp)
    comp.published = True
    comp.save()
    admin_client.post(reverse("competitions:callroom_edit", args=[comp.pk]), {"action": "publish"})
    cache.clear()
    calls = []
    monkeypatch.setattr(pdf, "render_pdf", lambda *a, **k: calls.append(1) or b"%PDF-callroom")
    url = reverse("competitions:callroom_pdf", args=[comp.pk])
    for _ in range(3):
        assert client.get(url).content == b"%PDF-callroom"
    assert len(calls) == 1
    admin_client.get(url)                                                          # организатор: всегда свежий
    assert len(calls) == 2
