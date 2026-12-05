"""Письма с повторной отправкой: если почтовый сервер не ответил, планировщик попробует ещё раз."""

import logging
from datetime import timedelta

from django.conf import settings
from django.core.mail import send_mail
from django.utils import timezone

from ..models import OutboxEmail

log = logging.getLogger(__name__)

# Паузы между попытками, минуты. После последней письмо помечается неотправленным.
BACKOFF = [10, 30, 60, 180, 360, 1440]


def next_delay(attempts: int) -> timedelta | None:
    """Пауза после attempts неудачных попыток; None, если попытки кончились."""
    if attempts < 1 or attempts > len(BACKOFF):
        return None
    return timedelta(minutes=BACKOFF[attempts - 1])


def _try(mail: OutboxEmail) -> bool:
    mail.attempts += 1
    try:
        send_mail(mail.subject, mail.body, settings.DEFAULT_FROM_EMAIL, mail.to, fail_silently=False)
    except Exception as exc:  # noqa: BLE001 любая ошибка почты: попробуем позже
        mail.error = f"{type(exc).__name__}: {exc}"[:2000]
        delay = next_delay(mail.attempts)
        mail.next_try = timezone.now() + delay if delay else None
        mail.failed = delay is None
        mail.save()
        return False
    mail.sent_at = timezone.now()
    mail.next_try = None
    mail.error = ""
    mail.save()
    return True


def queue(to: list[str], subject: str, body: str, *, try_now: bool = True) -> OutboxEmail:
    mail = OutboxEmail.objects.create(to=list(to), subject=subject[:255], body=body, next_try=timezone.now())
    if try_now:
        _try(mail)
    return mail


def retry_due(limit: int = 100) -> str:
    due = OutboxEmail.objects.filter(sent_at__isnull=True, failed=False, next_try__lte=timezone.now())
    sent = failed = 0
    for mail in due.order_by("next_try")[:limit]:
        if _try(mail):
            sent += 1
        else:
            failed += 1
    return f"отправлено {sent}, не удалось {failed}"
