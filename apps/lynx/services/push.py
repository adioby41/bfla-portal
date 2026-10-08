"""Мгновенные уведомления онлайн-страницы: приёмник Lynx говорит через Redis, что в соревновании появились данные."""

from asgiref.sync import async_to_sync
from channels.layers import get_channel_layer

from apps.live.consumers import group_name


def notify(competition_id: int, payload: dict) -> None:
    """Не должно ломать приём: если Redis недоступен, страница обновится опросом."""
    try:
        layer = get_channel_layer()
        if layer is not None:
            async_to_sync(layer.group_send)(group_name(competition_id), {"type": "online.event", "payload": payload})
    except Exception:  # noqa: BLE001
        pass
