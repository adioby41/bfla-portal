"""Защита портала: лимит попыток входа, хеш паролей, заголовки, проверка содержимого файлов, экранирование."""

from datetime import date

import pytest
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse

from apps.accounts.middleware import content_security_policy
from apps.accounts.services import throttle
from apps.accounts.uploads import UploadError, check_document, content_matches_extension
from apps.athletes.models import Athlete
from apps.accounts.models import Region
from tests.test_documents_submissions import world  # noqa: F401


@pytest.fixture(autouse=True)
def _clean_cache():
    cache.clear()
    yield
    cache.clear()


# --- лимит попыток входа -------------------------------------------------------

def test_throttle_counts_failures_per_username_and_ip():
    for _ in range(throttle.MAX_PER_USERNAME):
        assert not throttle.blocked("1.1.1.1", "Ivan")
        throttle.failed("1.1.1.1", "Ivan")
    assert throttle.blocked("2.2.2.2", " ivan ")   # тот же логин с другого адреса
    assert not throttle.blocked("2.2.2.2", "petr")
    throttle.succeeded("1.1.1.1", "ivan")
    assert not throttle.blocked("3.3.3.3", "ivan")


def test_login_blocked_after_many_wrong_passwords(client, db):
    get_user_model().objects.create_user("rep1", password="right-pass-123")
    for _ in range(throttle.MAX_PER_USERNAME):
        r = client.post(reverse("login"), {"username": "rep1", "password": "wrong"})
        assert "Неверный логин или пароль" in r.content.decode()
    # теперь даже верный пароль не принимается, пока не пройдёт окно
    r = client.post(reverse("login"), {"username": "rep1", "password": "right-pass-123"})
    assert r.status_code == 200 and "Слишком много неудачных попыток" in r.content.decode()
    cache.clear()
    r = client.post(reverse("login"), {"username": "rep1", "password": "right-pass-123"})
    assert r.status_code == 302


def test_admin_login_also_throttled(client, db):
    get_user_model().objects.create_superuser("boss", password="right-pass-123")
    url = reverse("admin:login")
    for _ in range(throttle.MAX_PER_USERNAME):
        client.post(url, {"username": "boss", "password": "wrong"})
    r = client.post(url, {"username": "boss", "password": "right-pass-123"})
    assert "Слишком много неудачных попыток" in r.content.decode()


def test_client_ip_from_proxy_header(rf):
    # Caddy ставит один адрес; если впереди окажется присланное посетителем значение, его не берём
    request = rf.get("/", HTTP_X_FORWARDED_FOR="5.6.7.8", REMOTE_ADDR="172.18.0.5")
    assert throttle.client_ip(request) == "5.6.7.8"
    spoofed = rf.get("/", HTTP_X_FORWARDED_FOR="1.1.1.1, 5.6.7.8", REMOTE_ADDR="172.18.0.5")
    assert throttle.client_ip(spoofed) == "5.6.7.8"
    assert throttle.client_ip(rf.get("/", REMOTE_ADDR="9.9.9.9")) == "9.9.9.9"


# --- пароли ---------------------------------------------------------------------

def test_passwords_stored_as_argon2_hash(db):
    user = get_user_model().objects.create_user("hash-check", password="some-pass-123")
    assert user.password.startswith("argon2$") and "some-pass-123" not in user.password


def test_old_pbkdf2_hash_upgraded_on_login(client, db):
    from django.contrib.auth.hashers import make_password

    user = get_user_model().objects.create_user("old-user")
    user.password = make_password("old-pass-123", hasher="pbkdf2_sha256")
    user.save()
    assert client.post(reverse("login"), {"username": "old-user", "password": "old-pass-123"}).status_code == 302
    user.refresh_from_db()
    assert user.password.startswith("argon2$")


# --- заголовки и cookie ---------------------------------------------------------

def test_security_headers_on_pages(client, db):
    r = client.get(reverse("login"))
    csp = r["Content-Security-Policy"]
    assert "frame-ancestors 'none'" in csp and "object-src 'none'" in csp and "form-action 'self'" in csp
    assert r["X-Frame-Options"] == "DENY"
    assert r["X-Content-Type-Options"] == "nosniff"
    assert r["Referrer-Policy"] == "strict-origin-when-cross-origin"
    assert "camera=()" in r["Permissions-Policy"]
    assert "Access-Control-Allow-Origin" not in r


def test_csp_allows_own_websocket_and_metrika():
    csp = content_security_policy("portal.bfla.eu", True)
    assert "connect-src 'self' wss://portal.bfla.eu https://mc.yandex.ru" in csp
    assert "https://cdnjs.cloudflare.com" in csp and "https://fonts.gstatic.com" in csp


def test_session_cookie_flags(settings):
    from django.conf import settings as s

    assert s.SESSION_COOKIE_HTTPONLY and s.SESSION_COOKIE_SAMESITE == "Lax"
    assert s.CSRF_COOKIE_SAMESITE == "Lax"


def test_csrf_required_on_forms(db):
    from django.test import Client

    strict = Client(enforce_csrf_checks=True)
    assert strict.post(reverse("login"), {"username": "x", "password": "y"}).status_code == 403


# --- файлы ----------------------------------------------------------------------

@pytest.mark.parametrize("name,head,ok", [
    ("a.pdf", b"%PDF-1.7\n", True),
    ("a.pdf", b"<html><script>", False),
    ("a.jpg", b"\xff\xd8\xff\xe0", True),
    ("a.png", b"\x89PNG\r\n\x1a\n", True),
    ("a.png", b"GIF89a", False),
    ("a.docx", b"PK\x03\x04", True),
    ("a.xls", b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1", True),
    ("a.heic", b"\x00\x00\x00\x18ftypheic", True),
    ("a.heic", b"<svg onload=x>", False),
    ("a.exe", b"MZ", False),
])
def test_content_matches_extension(name, head, ok):
    assert content_matches_extension(name, head) is ok


def test_check_document_rejects_html_renamed_to_pdf():
    with pytest.raises(UploadError):
        check_document(SimpleUploadedFile("polozhenie.pdf", b"<html><script>alert(1)</script>"))
    check_document(SimpleUploadedFile("polozhenie.pdf", b"%PDF-1.4 ok"))


def test_document_submission_checks_content(client, world):
    client.force_login(world["rep"])
    r = client.post(reverse("athletes:submit_document", args=[world["athlete"].pk]),
                    {"license_file": SimpleUploadedFile("license.pdf", b"<html>not a pdf</html>")})
    assert r.status_code == 200 and "не совпадает с его типом" in r.content.decode()


def test_competition_regulation_checks_content(db):
    from django.core.exceptions import ValidationError

    from apps.competitions.models import Competition

    c = Competition(name="Т", city="Минск", start_date=date(2027, 1, 1), end_date=date(2027, 1, 1))
    c.regulations = SimpleUploadedFile("pol.pdf", b"<html>")
    with pytest.raises(ValidationError) as exc:
        c.full_clean()
    assert "regulations" in exc.value.message_dict


# --- XSS ------------------------------------------------------------------------

def test_user_input_escaped_on_public_pages(client, db):
    evil = '<script>alert(1)</script>'
    athlete = Athlete.objects.create(last_name=evil, first_name='"><img src=x onerror=alert(2)>', sex="M",
                                     birth_date=date(2000, 1, 1), region=Region.objects.get(name="Брестская"))
    for url in (reverse("athletes:detail", args=[athlete.pk]), reverse("athletes:registry") + "?q=%3Cscript%3E"):
        html = client.get(url).content.decode()
        assert "<script>alert(1)" not in html and "<img src=x" not in html, url


# --- Вебвизор Метрики, robots.txt, CSP-выключатель ---------------------------------------

def test_webvisor_only_for_guests_on_public_pages(db, client, django_user_model, settings):
    settings.YANDEX_METRIKA_ID = "12345678"
    assert "webvisor: true" in client.get("/").content.decode()
    assert "webvisor: false" in client.get(reverse("login")).content.decode()
    user = django_user_model.objects.create_user("rep", password="long-pass-123")
    client.force_login(user)
    assert "webvisor: false" in client.get("/").content.decode()


def test_robots_txt_hides_service_pages_not_public_ones(db, client):
    r = client.get("/robots.txt")
    body = r.content.decode()
    assert r.status_code == 200 and r["Content-Type"].startswith("text/plain")
    assert "Disallow: /login/" in body and "Disallow: /manage/" in body
    assert "Disallow: /athletes/" not in body and "Disallow: /competitions/" not in body


def test_csp_report_only_switch(db, client, settings):
    settings.CSP_REPORT_ONLY = True
    r = client.get(reverse("login"))
    assert "Content-Security-Policy" not in r and "frame-ancestors" in r["Content-Security-Policy-Report-Only"]
