"""Время утверждения результатов вида.

Дима, 15.12.2026: если утверждение сняли и утвердили снова, а результаты не поменялись, на сайте и в итоговом
PDF остаётся первоначальное время утверждения. Поменялись — время новое."""

from ..models import ProtocolIssue
from . import documents


def _results_key(event) -> str:
    fresh = type(event).objects.select_related("discipline").get(pk=event.pk)   # без устаревшего prefetch
    return documents.content_key(fresh, ProtocolIssue.Kind.RESULTS)


def remember(event) -> list[str]:
    """Перед снятием утверждения: запомнить время и результаты. Возвращает поля для save(update_fields)."""
    if event.results_official_at is None:
        return []
    event.official_prev_at = event.results_official_at
    event.official_prev_hash = _results_key(event)
    return ["official_prev_at", "official_prev_hash"]


def confirmed_at(event, now):
    """Время нового утверждения: прежнее, если результаты те же, что были при снятии."""
    if event.official_prev_at and event.official_prev_hash and event.official_prev_hash == _results_key(event):
        return event.official_prev_at
    return now
