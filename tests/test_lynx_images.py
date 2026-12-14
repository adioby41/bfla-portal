"""Снимки от Сборщика LIMIT: фотофиниш к забегу, кадр VeriLynx к попытке с заступом."""

import io

import pytest
from django.urls import reverse
from PIL import Image

from apps.lynx.models import LiveAttempt, LiveRun
from apps.lynx.services import images, ingest, ingest_key
from tests.test_lynx_ingest import _feed, _setup
from tests.test_start_lists import comp  # noqa: F401


@pytest.fixture(autouse=True)
def _media(settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path


def _jpeg() -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (40, 20), "white").save(buf, "JPEG")
    return buf.getvalue()


def _post(client, key, kind, name, body=None):
    url = reverse("lynx:ingest_image") + f"?kind={kind}&name={name}"
    return client.post(url, data=body if body is not None else _jpeg(), content_type="image/jpeg",
                       HTTP_AUTHORIZATION=f"Bearer {key}")


def test_names():
    assert images.parse_finish("001-1-01.jpg") == (1, 1, 1)
    assert images.parse_finish("Event 012-3-02 full.JPG") == (12, 3, 2)
    assert images.parse_finish("001-1-01.lif") is None
    assert images.parse_field("015-1-01_121_2.jpg") == (15, 1, 121, 2)
    assert images.parse_field("015-1-01-121-2.jpeg") == (15, 1, 121, 2)
    assert images.parse_field("015-1-01.jpg") is None


def test_attempt_frame_attached_to_foul_and_mark_not_to_pass(db, client, comp):
    _setup(comp)
    _feed(ingest.Router(), 2001, "fieldlynx_stream_field_events.bin")
    key = ingest_key.issue(comp)
    r = _post(client, key, "field", "015-1-01_121_2.jpg")          # попытка 2 — заступ
    assert r.status_code == 200 and r.json()["status"] == "attached"
    assert LiveAttempt.objects.get(event_no=15, bib=121, attempt=2).photo
    r = _post(client, key, "field", "015-1-01_121_1.jpg")          # попытка 1 — 11.11: кадр тоже нужен
    assert r.json()["status"] == "attached"
    assert LiveAttempt.objects.get(event_no=15, bib=121, attempt=1).photo
    skip = LiveAttempt.objects.get(event_no=15, bib=154, kind="-")
    r = _post(client, key, "field", f"015-1-01_154_{skip.attempt}.jpg")   # пропуск: снимать нечего
    assert r.json()["status"] == "skipped"
    r = _post(client, key, "field", "015-1-01_999_1.jpg")          # попытки ещё нет: Сборщик повторит
    assert r.status_code == 409 and r.json() == {"ok": False, "error": "no_target", "retry": True}


def test_finish_image_to_run_and_refusals(db, client, comp):
    _setup(comp)
    key = ingest_key.issue(comp)
    assert _post(client, key, "finish", "003-1-02.jpg").status_code == 409
    LiveRun.objects.create(competition=comp, event_no=3, round=1, heat=2)
    r = _post(client, key, "finish", "003-1-02.jpg")
    assert r.status_code == 200 and r.json()["status"] == "attached"
    assert LiveRun.objects.get(event_no=3).photo.name.startswith("photofinish/")
    assert _post(client, "BFLA-1-" + "a" * 32, "finish", "003-1-02.jpg").status_code == 401
    assert _post(client, key, "finish", "003-1-02.jpg", body=b"<html>").json()["error"] == "bad_image"
    assert _post(client, key, "finish", "snimok.jpg").json()["error"] == "bad_name"
    assert _post(client, key, "other", "003-1-02.jpg").json()["error"] == "bad_kind"
    comp.lynx_live = False
    comp.save()
    r = _post(client, key, "finish", "003-1-02.jpg")
    assert r.status_code == 403 and r.json()["retry"] is True


def test_vertical_jump_frame_is_skipped_not_retried(db, client, comp):
    """Высота/шест: попытки по высотам, номер попытки из имени не однозначен. Портал отвечает skipped,
    чтобы Сборщик не повторял кадр до конца дня."""
    _setup(comp)
    _feed(ingest.Router(), 2001, "fieldlynx_stream_field_events.bin")
    hj = LiveAttempt.objects.filter(event_no=13, height__gt=0).first()
    assert hj is not None
    key = ingest_key.issue(comp)
    r = _post(client, key, "field", f"013-{hj.round}-01_{hj.bib}_2.jpg")
    assert r.status_code == 200 and r.json()["status"] == "skipped"
