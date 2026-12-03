"""Второй фактор для админки: django-otp, код из приложения (TOTP)."""

import pytest
from django.conf import settings
from django.urls import reverse
from django_otp.oath import TOTP
from django_otp.plugins.otp_totp.models import TOTPDevice

ADMIN_LOGIN = "/" + settings.ADMIN_URL + "login/"
ADMIN_INDEX = "/" + settings.ADMIN_URL


@pytest.fixture(autouse=True)
def _no_otp_delay(settings):
    # После неверного кода django-otp заставляет ждать 1, 2, 4… с; в тестах без пауз
    settings.OTP_TOTP_THROTTLE_FACTOR = 0


def code(device, shift=0):
    totp = TOTP(device.bin_key, device.step, device.t0, device.digits, device.drift)
    totp.time = totp.time + shift * device.step
    return f"{totp.token():0{device.digits}d}"


@pytest.fixture
def staff(db, django_user_model):
    return django_user_model.objects.create_user("boss", password="right-pass-123", is_staff=True,
                                                 is_superuser=True)


def login(client, token=""):
    return client.post(ADMIN_LOGIN, {"username": "boss", "password": "right-pass-123", "otp_token": token,
                                     "next": ADMIN_INDEX})


def test_without_device_admin_works_as_before(client, staff):
    r = login(client)
    assert r.status_code == 302 and client.get(ADMIN_INDEX).status_code == 200


def test_with_device_code_is_required(client, staff):
    device = TOTPDevice.objects.create(user=staff, name="Приложение", confirmed=True)
    assert "Введите код" in login(client).content.decode()
    assert "Нужен верный код" in login(client, "000000" if code(device) != "000000" else "111111").content.decode()
    r = login(client, code(device))
    assert r.status_code == 302
    assert client.get(ADMIN_INDEX).status_code == 200


def test_portal_login_does_not_open_admin_for_user_with_device(client, staff):
    TOTPDevice.objects.create(user=staff, name="Приложение", confirmed=True)
    client.force_login(staff)
    r = client.get(ADMIN_INDEX)
    assert r.status_code == 302 and ADMIN_LOGIN in r["Location"]


def test_required_flag_blocks_staff_without_device(client, staff, settings):
    settings.ADMIN_2FA_REQUIRED = True
    assert "включите его" in login(client).content.decode()
    client.force_login(staff)
    assert client.get(ADMIN_INDEX).status_code == 302


def test_setup_page_enables_and_disables(client, staff):
    client.force_login(staff)
    page = client.get(reverse("twofa"))
    assert page.status_code == 200 and "<svg" in page.content.decode()
    device = TOTPDevice.objects.get(user=staff)
    assert not device.confirmed
    assert client.post(reverse("twofa"), {"action": "enable", "token": "12"}).status_code == 200
    client.post(reverse("twofa"), {"action": "enable", "token": code(device)})
    device.refresh_from_db()
    assert device.confirmed
    # Код введён при включении: в этой же сессии админка открыта
    assert client.get(ADMIN_INDEX).status_code == 200
    client.post(reverse("twofa"), {"action": "disable", "token": code(device, shift=1)})
    assert not TOTPDevice.objects.filter(user=staff).exists()


def test_setup_page_only_for_staff(client, django_user_model):
    user = django_user_model.objects.create_user("rep", password="long-pass-123")
    client.force_login(user)
    assert client.get(reverse("twofa")).status_code == 403
