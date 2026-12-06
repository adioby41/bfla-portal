"""Письма раздела «Судейство». Идут через очередь писем: если почта не ответила, планировщик повторит."""

from apps.accounts.services import grants
from apps.jobs.services import outbox


def chair_emails(region) -> list[str]:
    """Председатель регКС региона; если его нет, председатель РКС."""
    qs = grants.active().filter(role="reg_chair", region=region).select_related("user")
    emails = [g.user.email for g in qs if g.user.email]
    if not emails:
        emails = [g.user.email for g in grants.active().filter(role="rks_chair").select_related("user") if g.user.email]
    return sorted(set(emails))


def new_candidate(judge, link: str) -> None:
    to = chair_emails(judge.region)
    if to:
        outbox.queue(to, f"Новая анкета судьи: {judge}",
                     f"{judge} ({judge.region}) заполнил анкету «Стать судьёй».\n\nПроверить: {link}")


def decided(judge, link: str) -> None:
    if not judge.email:
        return
    if judge.status == "active":
        subject, body = "Вы подтверждены судьёй", "Коллегия подтвердила вашу анкету. Кабинет судьи открыт."
    else:
        subject, body = "Анкета судьи отклонена", f"Коллегия отклонила анкету. Причина: {judge.reject_reason}"
    outbox.queue([judge.email], subject, f"{body}\n\n{link}")


def past_returned(item, link: str) -> None:
    if item.judge.email:
        outbox.queue([item.judge.email], f"Старт возвращён: {item.name}",
                     f"Коллегия вернула прошлый старт «{item}». Комментарий: {item.comment}\n\n{link}")


def invite(email: str, region, link: str) -> None:
    outbox.queue([email], "Приглашение в судейский раздел портала БФЛА",
                 f"Вас пригласили зарегистрироваться судьёй ({region}).\n\n"
                 f"Задайте пароль по ссылке, затем заполните анкету судьи:\n{link}\n\n"
                 "Ссылка действует 3 дня.")
