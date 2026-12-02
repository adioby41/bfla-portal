"""Ограничение попыток входа: подбор пароля с одного адреса или к одному логину.

Счётчики неудачных входов лежат в общем кэше (Redis на сервере), окно 15 минут.
Успешный вход сбрасывает счётчик логина."""

import hashlib

from django.core.cache import cache

WINDOW = 15 * 60
MAX_PER_IP = 20         # неудачных входов с одного адреса за окно
MAX_PER_USERNAME = 10   # неудачных входов в один логин за окно

MESSAGE = "Слишком много неудачных попыток входа. Подождите 15 минут и попробуйте снова."


def client_ip(request) -> str:
    """Адрес посетителя. Caddy перед сайтом сам пишет X-Forwarded-For и не пропускает присланный клиентом."""
    forwarded = request.META.get("HTTP_X_FORWARDED_FOR", "")
    return forwarded.split(",")[0].strip() or request.META.get("REMOTE_ADDR", "")


def _keys(ip: str, username: str) -> tuple[str, str]:
    user_hash = hashlib.sha256(username.strip().lower().encode()).hexdigest()[:32]
    return f"login-fail:ip:{ip}", f"login-fail:user:{user_hash}"


def blocked(ip: str, username: str) -> bool:
    ip_key, user_key = _keys(ip, username)
    return (cache.get(ip_key) or 0) >= MAX_PER_IP or (cache.get(user_key) or 0) >= MAX_PER_USERNAME


def failed(ip: str, username: str) -> None:
    for key in _keys(ip, username):
        if not cache.add(key, 1, WINDOW):
            try:
                cache.incr(key)
            except ValueError:  # ключ успел истечь между add и incr
                cache.set(key, 1, WINDOW)


def succeeded(ip: str, username: str) -> None:
    cache.delete(_keys(ip, username)[1])
