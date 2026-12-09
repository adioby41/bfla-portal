"""Проверки загружаемых файлов: тип положения, распакованный объём xlsx, настоящие картинки, заголовки отдачи."""

import io
import zipfile

import pytest
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from PIL import Image

from apps.accounts import uploads


def _png() -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (4, 4)).save(buf, "PNG")
    return buf.getvalue()


def test_document_fields_reject_html_and_svg():
    for name in ("x.html", "x.svg", "x.js"):
        with pytest.raises(ValidationError):
            uploads.document_extensions(SimpleUploadedFile(name, b"<script>"))
    uploads.document_extensions(SimpleUploadedFile("Положение.PDF", b"%PDF"))


def test_zip_bomb_xlsx_is_refused():
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("xl/big.xml", b"0" * (uploads.MAX_EXCEL_UNPACKED + 1))
    with pytest.raises(uploads.UploadError):
        uploads.open_workbook(buf.getvalue())
    with pytest.raises(uploads.UploadError):
        uploads.open_workbook(b"not a zip")


def test_photo_must_be_real_image():
    uploads.check_image(SimpleUploadedFile("001-1-01.png", _png()))
    with pytest.raises(uploads.UploadError):
        uploads.check_image(SimpleUploadedFile("001-1-01.jpg", b"<html><script>alert(1)</script>"))


def test_public_media_served_with_safe_headers(db, client, settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path
    (tmp_path / "competitions").mkdir()
    (tmp_path / "competitions" / "a.png").write_bytes(_png())
    (tmp_path / "competitions" / "b.pdf").write_bytes(b"%PDF-1.4")
    png = client.get("/media/competitions/a.png")
    assert png.status_code == 200 and "sandbox" in png["Content-Security-Policy"]
    assert png["X-Content-Type-Options"] == "nosniff"
    pdf = client.get("/media/competitions/b.pdf")
    assert pdf["X-Content-Type-Options"] == "nosniff" and "Content-Security-Policy" not in pdf


def test_competition_page_has_social_preview(db, client):
    from datetime import timedelta

    from django.utils import timezone

    from apps.competitions.models import AgeGroup, Competition

    today = timezone.localdate()
    comp = Competition.objects.create(name='Турнир "ДИНАМО"', city="Минск", season="indoor", start_date=today,
                                      end_date=today + timedelta(days=1), entries_deadline=timezone.now())
    AgeGroup.objects.create(competition=comp, category="U18", birth_year_from=2010, birth_year_to=2011)
    page = client.get(f"/competitions/{comp.pk}/").content.decode()
    assert '<meta property="og:title" content="Турнир &quot;ДИНАМО&quot;">' in page
    assert 'og:image" content="http://testserver/static/img/og-default.png"' in page
    assert "Минск" in page.split('og:description" content="')[1].split('">')[0]
    comp.image = "competitions/images/cover.jpg"
    comp.save()
    page = client.get(f"/competitions/{comp.pk}/").content.decode()
    assert 'og:image" content="http://testserver/media/competitions/images/cover.jpg"' in page
    online = client.get(f"/competitions/{comp.pk}/online/").content.decode()
    assert "og:title\" content=\"Онлайн-результаты · " in online


def test_private_media_not_reachable_through_public_folder(db, client, settings, tmp_path):
    """«athletes/%2e%2e/documents/…» раньше проходило проверку как открытая папка и отдавало закрытый документ."""
    settings.MEDIA_ROOT = str(tmp_path)
    (tmp_path / "athletes").mkdir()
    (tmp_path / "competitions").mkdir()
    (tmp_path / "documents").mkdir()
    (tmp_path / "judging" / "proof").mkdir(parents=True)
    (tmp_path / "documents" / "secret.pdf").write_bytes(b"%PDF secret")
    (tmp_path / "judging" / "proof" / "p.pdf").write_bytes(b"%PDF proof")
    for url in ("/media/documents/secret.pdf",
                "/media/athletes/%2e%2e/documents/secret.pdf",
                "/media/athletes/..%2fdocuments/secret.pdf",
                "/media/competitions/%2e%2e/judging/proof/p.pdf",
                "/media/fouls/%2e%2e/documents/secret.pdf"):
        assert client.get(url).status_code in (403, 404), url
    assert client.get("/media/../../etc/passwd").status_code == 404
