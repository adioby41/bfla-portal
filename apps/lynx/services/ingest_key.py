"""Ключ соревнования для Сборщика LIMIT: «BFLA-<id соревнования>-<32 буквы и цифры>».

В базе хранится только SHA-256. Новый ключ сразу отменяет старый: открытые соединения закрываются при следующей
проверке (раз в 20 секунд)."""

from __future__ import annotations

import hashlib
import hmac
import re
import secrets
import string
from datetime import date, timedelta

from django.utils import timezone

from apps.competitions.models import Competition

ALPHABET = string.ascii_letters + string.digits
KEY_RE = re.compile(r"^BFLA-(\d{1,9})-([A-Za-z0-9]{32})$")


def digest(key: str) -> str:
    return hashlib.sha256(key.strip().encode()).hexdigest()


def issue(competition: Competition) -> str:
    """Новый ключ. Возвращается один раз, в базе остаётся хеш."""
    key = f"BFLA-{competition.pk}-" + "".join(secrets.choice(ALPHABET) for _ in range(32))
    competition.lynx_key_hash = digest(key)
    competition.lynx_key_at = timezone.now()
    competition.save(update_fields=["lynx_key_hash", "lynx_key_at"])
    return key


def find(key: str) -> Competition | None:
    """Соревнование по ключу или None (нет такого, отозван, кривой формат)."""
    m = KEY_RE.match((key or "").strip())
    if not m:
        return None
    comp = Competition.objects.filter(pk=int(m.group(1))).first()
    if comp is None or not comp.lynx_key_hash:
        return None
    return comp if hmac.compare_digest(comp.lynx_key_hash, digest(key)) else None


def mask(key: str) -> str:
    """Для журналов: только начало ключа."""
    key = (key or "").strip()
    return key[:12] + "…" if len(key) > 12 else "…"


EARLY_DAYS = 7    # ключ работает за неделю до старта: настроить ноутбуки и Сборщики


def refusal(competition: Competition, today: date | None = None) -> str | None:
    """Почему нельзя принимать сейчас: not_today, not_live или None. Тестовое соревнование принимает в любой день."""
    today = today or timezone.localdate()
    if not competition.is_test and not (competition.start_date - timedelta(days=EARLY_DAYS) <= today <= competition.end_date + timedelta(days=1)):
        return "not_today"
    if not competition.lynx_live:
        return "not_live"
    return None
