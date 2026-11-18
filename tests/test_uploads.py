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
