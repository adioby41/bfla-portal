"""Второй фактор: настройка, проверка кода, запасные коды, доверенные устройства."""

import hashlib
import secrets
import time
from datetime import timedelta

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from ..models import TrustedDevice, TwoFactor
from . import role_rules, totp

COOKIE = "bfla_device"
REMEMBER_DAYS = 30
SESSION_KEY = "two_factor_ok"


def enforced() -> bool:
    """Включено ли требование: без второго фактора роли председателей и администраторов не действуют."""
    return getattr(settings, "TWO_FACTOR_ENFORCE", False)


def needs(user) -> bool:
    """Нужен ли пользователю второй фактор по его ролям (без учёта того, настроен ли он)."""
    if not user.is_authenticated:
        return False
    if user.is_superuser:
        return True
    from .grants import active
    return active(user).filter(role__in=role_rules.NEEDS_2FA).exists()


def get(user) -> TwoFactor | None:
    return TwoFactor.objects.filter(user=user).first()


def is_on(user) -> bool:
    tf = get(user)
    return bool(tf and tf.active)


def start(user) -> TwoFactor:
    """Новый секрет для настройки. Пока код не подтверждён, прежний второй фактор (если был) не трогаем."""
    tf, _ = TwoFactor.objects.get_or_create(user=user, defaults={"secret": totp.new_secret()})
    if not tf.active:
        tf.secret = totp.new_secret()
        tf.save(update_fields=["secret"])
    return tf


@transaction.atomic
def confirm(user, code: str) -> list[str] | None:
    """Подтверждение настройки первым кодом. Возвращает запасные коды (показываются один раз)."""
    tf = TwoFactor.objects.select_for_update().filter(user=user).first()
    if not tf:
        return None
    counter = totp.verify(tf.secret, code, time.time(), tf.last_counter)
    if counter is None:
        return None
    codes = totp.new_backup_codes()
    tf.last_counter = counter
    tf.confirmed_at = timezone.now()
    tf.backup_hashes = [totp.hash_code(c, str(user.pk)) for c in codes]
    tf.save()
    return codes


@transaction.atomic
def check(user, code: str) -> bool:
    """Код из приложения или запасной код (запасной сгорает после использования)."""
    tf = TwoFactor.objects.select_for_update().filter(user=user, confirmed_at__isnull=False).first()
    if not tf:
        return False
    counter = totp.verify(tf.secret, code, time.time(), tf.last_counter)
    if counter is not None:
        tf.last_counter = counter
        tf.save(update_fields=["last_counter"])
        return True
    h = totp.hash_code(code, str(user.pk))
    if h in tf.backup_hashes:
        tf.backup_hashes = [x for x in tf.backup_hashes if x != h]
        tf.save(update_fields=["backup_hashes"])
        return True
    return False


def disable(user) -> None:
    TwoFactor.objects.filter(user=user).delete()
    TrustedDevice.objects.filter(user=user).delete()


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def remember(user, user_agent: str = "") -> str:
    token = secrets.token_urlsafe(32)
    TrustedDevice.objects.create(user=user, token_hash=_hash(token), user_agent=user_agent[:255],
                                 expires_at=timezone.now() + timedelta(days=REMEMBER_DAYS))
    return token


def trusted(user, token: str | None) -> bool:
    if not token:
        return False
    return TrustedDevice.objects.filter(user=user, token_hash=_hash(token), expires_at__gt=timezone.now()).exists()
