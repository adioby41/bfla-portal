"""Планировщик и очередь писем с повторной отправкой."""

from datetime import timedelta
from unittest import mock

from django.core import mail
from django.core.management import call_command
from django.utils import timezone

from apps.jobs.models import JobRun, OutboxEmail
from apps.jobs.services import outbox


def test_backoff():
    assert outbox.next_delay(1) == timedelta(minutes=10)
    assert outbox.next_delay(6) == timedelta(hours=24)
    assert outbox.next_delay(7) is None


def test_failed_mail_is_retried_then_sent(db):
    with mock.patch("apps.jobs.services.outbox.send_mail", side_effect=OSError("SMTP недоступен")):
        m = outbox.queue(["a@example.org"], "Тема", "Текст")
    m.refresh_from_db()
    assert m.sent_at is None and m.attempts == 1 and "SMTP" in m.error
    assert outbox.retry_due() == "отправлено 0, не удалось 0"     # ещё рано
    OutboxEmail.objects.filter(pk=m.pk).update(next_try=timezone.now())
    # В тесте всё идёт внутри транзакции: на PostgreSQL close_old_connections закрыл бы подключение посреди неё
    with mock.patch("apps.jobs.management.commands.run_scheduler.close_old_connections"):
        call_command("run_scheduler", "--once")
    m.refresh_from_db()
    assert m.sent_at and len(mail.outbox) == 1
    assert JobRun.objects.get(name="email_retry").ok


def test_gives_up_after_last_attempt(db):
    with mock.patch("apps.jobs.services.outbox.send_mail", side_effect=OSError("нет")):
        m = outbox.queue(["a@example.org"], "Тема", "Текст")
        for _ in range(6):
            OutboxEmail.objects.filter(pk=m.pk).update(next_try=timezone.now())
            outbox.retry_due()
    m.refresh_from_db()
    assert m.failed and m.attempts == 7 and m.next_try is None
