"""Утверждение результатов вида и пересмотр (Дима, 15.12.2026).

- Утверждённый вид править нельзя. Чтобы править, секретарь нажимает «Пересмотр»: подан протест, вид получает
  статус «Пересмотр» (красный), его видят все — в онлайне, в «Результатах», на странице вида. Результаты остаются на
  виду, правка открыта.
- Секретарь утверждает снова. Результаты поменялись: статус «утверждён с правками», время новое. Не поменялись:
  возвращается первоначальное утверждение, время прежнее.
"""

from django.utils import timezone

from ..models import ProtocolIssue
from . import documents


def results_key(event) -> str:
    fresh = type(event).objects.select_related("discipline").get(pk=event.pk)   # без устаревшего prefetch
    return documents.content_key(fresh, ProtocolIssue.Kind.RESULTS)


def in_review(event) -> bool:
    return bool(event.results_official_at and event.review_at)


def locked(event, round_no: int | None = None) -> bool:
    """Круг утверждён и не на пересмотре: результаты не правятся ни вручную, ни из Lynx."""
    from apps.live.services.board import is_round_official

    if event.review_at:
        return False
    if round_no is None:
        from .advance import last_round

        round_no = last_round(event)
    return is_round_official(event, round_no)


def start_review(event) -> None:
    """«Пересмотр»: запомнить результаты на момент протеста, чтобы при утверждении понять, были ли правки."""
    event.review_at = timezone.now()
    event.review_hash = results_key(event)
    event.save(update_fields=["review_at", "review_hash"])


def finish_review(event, now) -> bool:
    """Утверждение после пересмотра. True — были правки (новое время, «с правками»), False — прежнее утверждение."""
    changed = results_key(event) != event.review_hash
    if changed:
        event.results_official_at = now
        event.official_amended = True
    event.review_at = None
    event.review_hash = ""
    return changed


def label(event) -> str:
    """Подпись статуса для сайта и PDF."""
    if event.review_at:
        return "Пересмотр"
    return "Утверждён с правками" if event.official_amended else "Утверждён"
