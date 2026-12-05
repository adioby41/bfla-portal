"""Второй фактор входа: код из приложения, запасные коды, доверенное устройство, отключение ролей без кода."""

import time

import pytest
from django.contrib.auth import get_user_model
from django.test import override_settings
from django.urls import reverse

from apps.accounts.models import Profile, TwoFactor
from apps.accounts.roles import is_federation_admin
from apps.accounts.services import grants, totp
from apps.accounts.services import two_factor as tf


def test_rfc6238_vector():
    # RFC 6238, приложение B: ключ "12345678901234567890", T = 59 c → 94287082 (8 цифр), берём 6 последних
    secret = "GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ"
    assert totp.code_at(secret, 59 // 30) == "287082"


def test_verify_window_and_replay():
    s = totp.new_secret()
    now = 1_700_000_000
    code = totp.code_at(s, now // 30)
    counter = totp.verify(s, code, now)
    assert counter == now // 30
    assert totp.verify(s, code, now, last_counter=counter) is None       # повторно тот же код нельзя
    assert totp.verify(s, totp.code_at(s, now // 30 - 1), now) is not None  # 30 секунд расхождения часов
    assert totp.verify(s, totp.code_at(s, now // 30 - 3), now) is None
    assert totp.verify(s, "12345", now) is None


def admin_user(name="adm"):
    u = get_user_model().objects.create_user(name, password="x")
    Profile.objects.create(user=u, role=Profile.Role.ADMIN)
    return u


def enable(user):
    tf.start(user)
    s = TwoFactor.objects.get(user=user).secret
    return tf.confirm(user, totp.code_at(s, int(time.time() // 30)))


def test_setup_and_backup_codes(db):
    u = admin_user()
    assert tf.needs(u) and not tf.is_on(u)
    codes = enable(u)
    assert tf.is_on(u) and len(codes) == 10
    assert tf.check(u, codes[0].upper())
    assert not tf.check(u, codes[0])      # запасной код одноразовый
    assert not tf.check(u, "000000")


def test_login_requires_code_then_remembers_device(db, client):
    u = admin_user()
    codes = enable(u)
    client.force_login(u)
    r = client.get(reverse("athletes:review"))
    assert r.status_code == 302 and r.url.startswith(reverse("two_factor_verify"))
    r = client.post(reverse("two_factor_verify"), {"code": "111111", "next": "/federation/changes/"})
    assert "не подошёл" in r.content.decode()
    r = client.post(reverse("two_factor_verify"), {"code": codes[1], "next": "/federation/changes/",
                                                   "remember": "1"})
    assert r.status_code == 302 and r.url == "/federation/changes/"
    assert client.get(reverse("athletes:review")).status_code == 200
    cookie = r.cookies[tf.COOKIE].value
    client.logout()
    client.force_login(u)
    client.cookies[tf.COOKIE] = cookie
    assert client.get(reverse("athletes:review")).status_code == 200


@override_settings(TWO_FACTOR_ENFORCE=True)
def test_enforced_roles_inactive_without_code(db, client):
    u = admin_user()
    u.two_factor_ok = False
    assert not is_federation_admin(u)
    assert "admin" not in grants.active_roles(u)
    client.force_login(u)
    assert client.get(reverse("athletes:review")).status_code == 403
    page = client.get(reverse("two_factor")).content.decode()
    assert "обязателен" in page
    client.post(reverse("two_factor"), {"action": "start"})
    s = TwoFactor.objects.get(user=u).secret
    r = client.post(reverse("two_factor"), {"action": "confirm", "code": totp.code_at(s, int(time.time() // 30))})
    assert "Запасные коды" in r.content.decode()
    assert client.get(reverse("athletes:review")).status_code == 200


def test_plain_users_untouched(db, client):
    u = get_user_model().objects.create_user("rep", password="x")
    client.force_login(u)
    assert "вход по коду" not in client.get("/").content.decode().lower()
