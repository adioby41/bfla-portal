"""Мгновенные уведомления онлайн-страницы: приёмник Lynx говорит через Redis, что в соревновании появились данные."""

from asgiref.sync import async_to_sync
from channels.layers import get_channel_layer

from apps.live.consumers import group_name


def notify(competition_id: int, payload: dict, event_id: int | None = None, event_no: int | None = None) -> None:
    """Не должно ломать приём: если Redis недоступен, страница обновится опросом.
    event_id / event_no: какой вид изменился (страница этого вида обновится, остальные ответят «без изменений»);
    не указан — изменилось неизвестно что, обновятся все виды."""
    if payload.get("t") != "timer":
        bump_version(competition_id)
        bump_event(competition_id, event_id, event_no)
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


def _bump(key: str) -> None:
    from django.core.cache import cache

    try:
        if not cache.add(key, 1, 24 * 3600):
            cache.incr(key)
    except Exception:  # noqa: BLE001
        pass


def bump_event(competition_id: int, event_id: int | None = None, event_no: int | None = None) -> None:
    """Версия данных одного вида (по id вида и по номеру Lynx); без вида — общая версия, она есть в метке каждого вида."""
    if event_id is not None:
        _bump(f"onlinever:{competition_id}:id:{event_id}")
    if event_no is not None:
        _bump(f"onlinever:{competition_id}:no:{event_no}")
    if event_id is None and event_no is None:
        _bump(f"onlinever:{competition_id}:all")


def event_tag(competition_id: int, event_id: int, event_no: int | None) -> str:
    """Метка данных страницы вида: меняется, когда пришло что-то для этого вида или неизвестно для какого."""
    from django.core.cache import cache

    keys = [f"onlinever:{competition_id}:all", f"onlinever:{competition_id}:id:{event_id}",
            f"onlinever:{competition_id}:no:{event_no}"]
    try:
        got = cache.get_many(keys)
    except Exception:  # noqa: BLE001
        return ""
    return ".".join(str(got.get(k) or 0) for k in keys)
