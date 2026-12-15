"""Стартовые lynx.evt для Сборщика LIMIT по ключу соревнования: GET /lynx/ingest/evt/ (ТЗ LIMIT 15.12.2026)."""

from datetime import timedelta

import pytest
from django.core.cache import cache
from django.urls import reverse
from django.utils import timezone

from apps.lynx.services import ingest_key
from tests.test_start_lists import comp  # noqa: F401


@pytest.fixture(autouse=True)
def _clear_cache():
    cache.clear()
    yield
    cache.clear()


def _get(client, key, kind="track", etag=None):
    headers = {"HTTP_AUTHORIZATION": f"Bearer {key}"}
    if etag:
        headers["HTTP_IF_NONE_MATCH"] = etag
    return client.get(reverse("lynx:ingest_evt") + f"?kind={kind}", **headers)


def _live(comp):
    comp.lynx_live = True
    comp.start_date = comp.end_date = timezone.localdate()
    comp.save()


def test_evt_by_key_same_bytes_etag_304(db, client, admin_client, comp):
    _live(comp)
    key = ingest_key.issue(comp)
    assert _get(client, key).json() == {"error": "no_start_lists", "retry": True}       # старта ещё нет
    admin_client.post(reverse("protocols:build", args=[comp.pk]))
    for kind in ("track", "field", "verilynx"):
        response = _get(client, key, kind)
        assert response.status_code == 200
        site = admin_client.get(reverse("protocols:lynx_evt", args=[comp.pk]) + f"?kind={kind}")
        assert response.content == site.content                                         # побайтно как кнопка
        assert int(response["X-Lynx-Heats"]) > 0 and response["Last-Modified"]
        again = _get(client, key, kind, etag=response["ETag"])
        assert again.status_code == 304 and again.content == b"" and again["ETag"] == response["ETag"]
    first = _get(client, key)
    # стартовые изменились (новый вид со стартом): после кеша ETag другой
    run60 = comp.events.get(discipline__code="run-60")
    run60.lynx_number = 77
    run60.save()
    cache.clear()
    changed = _get(client, key, etag=first["ETag"])
    assert changed.status_code == 200 and changed["ETag"] != first["ETag"]


def test_evt_refusals(db, client, comp):
    assert _get(client, "BFLA-1-" + "a" * 32).status_code == 401
    assert _get(client, "").json() == {"error": "bad_key"}
    key = ingest_key.issue(comp)
    comp.lynx_live = False
    comp.start_date = comp.end_date = timezone.localdate()
    comp.save()
    response = _get(client, key)
    assert response.status_code == 403 and response.json() == {"error": "not_live", "retry": True}
    comp.lynx_live = True
    comp.start_date = comp.end_date = timezone.localdate() + timedelta(days=8)
    comp.save()
    assert _get(client, key).json()["error"] == "not_today"
    old = key
    ingest_key.issue(comp)
    assert _get(client, old).status_code == 401
