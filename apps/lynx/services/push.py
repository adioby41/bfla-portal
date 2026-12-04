"""Мгновенные уведомления онлайн-страницы: приёмник Lynx говорит через Redis, что в соревновании появились данные."""

from asgiref.sync import async_to_sync
from channels.layers import get_channel_layer

from apps.live.consumers import group_name


def notify(competition_id: int, payload: dict) -> None:
    """Не должно ломать приём: если Redis недоступен, страница обновится опросом."""
    if payload.get("t") != "timer":
        bump_version(competition_id)
    try:
        layer = get_channel_layer()
        if layer is not None:
            async_to_sync(layer.group_send)(group_name(competition_id), {"type": "online.event", "payload": payload})
    except Exception:  # noqa: BLE001
        pass


def version(competition_id: int) -> int:
    """Номер версии данных онлайна соревнования: растёт с каждым изменением (ключ кеша страниц онлайна)."""
    from django.core.cache import cache

    try:
        return int(cache.get(f"onlinever:{competition_id}") or 0)
    except Exception:  # noqa: BLE001
        return 0


def bump_version(competition_id: int) -> None:
    from django.core.cache import cache

    key = f"onlinever:{competition_id}"
    try:
        if not cache.add(key, 1, 24 * 3600):
            cache.incr(key)
    except Exception:  # noqa: BLE001
        pass
