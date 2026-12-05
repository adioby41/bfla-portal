"""Письма представителям о решении секретаря по заявке.

Текст письма собирает чистая функция status_message, отправка отдельно в send_status.
Без EMAIL_HOST в окружении письма никуда не уходят (см. config/settings.py).
"""

import logging

from django.conf import settings
from django.core.mail import send_mail

from apps.accounts.models import Profile

from ..models import Entry

log = logging.getLogger(__name__)

_SUBJECT = {
    Entry.Status.ACCEPTED: "Заявка принята",
    Entry.Status.RETURNED: "Заявка возвращена на доработку",
    Entry.Status.REJECTED: "Заявка отклонена",
}

_LEAD = {
    Entry.Status.ACCEPTED: "Секретарь принял заявку команды.",
    Entry.Status.RETURNED: "Секретарь вернул заявку на доработку. Исправьте замечания и отправьте её снова.",
    Entry.Status.REJECTED: "Секретарь отклонил заявку команды.",
}


def status_message(status: str, competition: str, organization: str, comment: str = "",
                   link: str = "") -> tuple[str, str] | None:
    """Тема и текст письма для нового статуса. None, если о таком статусе не пишем."""
    if status not in _SUBJECT:
        return None
    lines = [f"{organization}, {competition}.", "", _LEAD[status]]
    if comment.strip():
        lines += ["", f"Комментарий секретаря: {comment.strip()}"]
    if link:
        lines += ["", f"Заявка: {link}"]
    return f"{_SUBJECT[status]}: {competition}", "\n".join(lines)


def recipients(entry: Entry) -> list[str]:
    """Адреса представителей команды и того, кто отправил заявку, без повторов."""
    emails = list(
        Profile.objects.filter(organization=entry.organization, role=Profile.Role.REPRESENTATIVE,
                               user__is_active=True)
        .values_list("user__email", flat=True)
    )
    if entry.submitted_by and entry.submitted_by.is_active:
        emails.append(entry.submitted_by.email)
    seen, result = set(), []
    for email in emails:
        key = (email or "").strip().lower()
        if key and key not in seen:
            seen.add(key)
            result.append(email.strip())
    return result


def send_status(entry: Entry, link: str = "") -> int:
    """Отправляет письмо о текущем статусе заявки. Сбой почты не должен ломать работу секретаря."""
    message = status_message(entry.status, str(entry.competition), str(entry.organization), entry.comment, link)
    to = recipients(entry)
    if not message or not to:
        return 0
    try:
        sent = send_mail(message[0], message[1], settings.DEFAULT_FROM_EMAIL, to, fail_silently=False)
    except Exception:  # noqa: BLE001 почта вторична, решение секретаря уже сохранено
        log.exception("Не удалось отправить письмо о заявке %s", entry.pk)
        # Планировщик повторит отправку (apps/jobs, раз в 10 минут)
        from apps.jobs.services import outbox
        outbox.queue(to, message[0], message[1], try_now=False)
        return 0
    # Консольная почта (нет EMAIL_HOST) только пишет в журнал: секретарю об отправке не сообщаем.
    return 0 if settings.EMAIL_BACKEND.endswith("console.EmailBackend") else sent
