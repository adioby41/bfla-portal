"""Обложки соревнований: в календаре отдаётся WebP-превью 640 px, а не загруженный оригинал."""
from datetime import date, datetime, timezone
from io import BytesIO

import pytest
from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from django.urls import reverse
from PIL import Image

from apps.competitions.models import Competition
from apps.competitions.services.images import make_thumb, thumb_name


def _jpg(width, height):
    out = BytesIO()
    Image.new("RGB", (width, height), (35, 35, 87)).save(out, "JPEG")
    return out.getvalue()


def _competition(**kwargs):
    return Competition.objects.create(
        name="Обложка", city="Минск", start_date=date(2027, 1, 14), end_date=date(2027, 1, 16),
        entries_deadline=datetime(2027, 1, 12, tzinfo=timezone.utc), **kwargs)


def test_thumb_name():
    assert thumb_name("competitions/images/cover.jpg") == "competitions/thumbs/cover-640.webp"


def test_make_thumb_shrinks_and_keeps_small():
    big = Image.open(BytesIO(make_thumb(BytesIO(_jpg(2000, 1125)))))
    assert big.format == "WEBP" and big.size == (640, 360)
    small = Image.open(BytesIO(make_thumb(BytesIO(_jpg(300, 169)))))
    assert small.size == (300, 169)  # маленькую не растягиваем


@pytest.mark.django_db
def test_home_shows_webp_cover(client):
    comp = _competition()
    comp.image.save("cover.jpg", ContentFile(_jpg(1600, 900)))
    html = client.get(reverse("competitions:home")).content.decode()
    assert "competitions/thumbs/cover-640.webp" in html
    assert comp.image.url not in html
    assert default_storage.exists("competitions/thumbs/cover-640.webp")


@pytest.mark.django_db
def test_broken_image_falls_back_to_original():
    comp = _competition()
    comp.image.save("broken.jpg", ContentFile(b"not an image"))
    assert comp.cover_url == comp.image.url


@pytest.mark.django_db
def test_no_image_shows_stub(client):
    _competition()
    html = client.get(reverse("competitions:home")).content.decode()
    assert "logo-bfla-white.webp" in html
