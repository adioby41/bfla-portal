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


# ───── назначения (ТЗ 5.3, 9) ─────

def _site(path: str) -> str:
    from django.conf import settings
    return f"https://{getattr(settings, 'SITE_HOST', '') or 'portal.bfla.eu'}{path}"


def _me() -> str:
    from django.urls import reverse
    return _site(reverse("judging:me"))


def _staff_url(cj) -> str:
    from django.urls import reverse
    return _site(reverse("judging:comp", args=[cj.competition_id]))


def _dates(c) -> str:
    return f"{c.start_date:%d.%m.%Y}" + (f"–{c.end_date:%d.%m.%Y}" if c.end_date != c.start_date else "")


def staff_emails(cj) -> list[str]:
    """ГС, ГСС и тот, кто утверждает состав."""
    from apps.judging.models import REGIONAL_LEVELS
    emails = set(g.user.email for g in grants.active().filter(
        role__in=("chief_judge", "chief_secretary"), competition_id=cj.competition_id).select_related("user")
        if g.user.email)
    if cj.level in REGIONAL_LEVELS:
        emails.update(chair_emails(cj.region))
    else:
        emails.update(g.user.email for g in grants.active().filter(role="rks_chair").select_related("user")
                      if g.user.email)
    return sorted(emails)


def assigned(a, link="") -> None:
    if not a.judge.email:
        return
    c = a.cj.competition
    outbox.queue([a.judge.email], f"Назначение: {c.name}",
                 f"Вы утверждены в судейский состав.\n\n{c.name}\n{_dates(c)}, {c.city}\nДолжность: {a.position}\n\n"
                 f"Подтвердите или откажитесь до {a.reply_by:%d.%m.%Y} в кабинете судьи:\n{link or _me()}")


def reminder(a) -> None:
    if not a.judge.email:
        return
    c = a.cj.competition
    outbox.queue([a.judge.email], f"Напоминание: ответьте на назначение до {a.reply_by:%d.%m.%Y}",
                 f"{c.name}, {_dates(c)}. Должность: {a.position}.\n\nЕсли не ответить до "
                 f"{a.reply_by:%d.%m.%Y}, назначение снимется, а в личном деле появится пометка.\n\n{_me()}")


def declined(a, link="") -> None:
    to = staff_emails(a.cj)
    if to:
        c = a.cj.competition
        outbox.queue(to, f"Отказ судьи: {a.judge}, {c.name}",
                     f"{a.judge} отказался от назначения ({a.position}). Причина: {a.reason}\n\n"
                     f"Место снова свободно: {link or _staff_url(a.cj)}")


def no_reply(a) -> None:
    to = staff_emails(a.cj)
    if to:
        c = a.cj.competition
        outbox.queue(to, f"Не ответил в срок: {a.judge}, {c.name}",
                     f"{a.judge} не ответил на назначение ({a.position}) до {a.reply_by:%d.%m.%Y}. Назначение "
                     f"снято, место вернулось в подбор.\n\n{_staff_url(a.cj)}")


def board_opened(cj, emails: list[str]) -> None:
    c = cj.competition
    for e in emails:
        outbox.queue([e], f"Нужны судьи: {c.name}",
                     f"Открыт набор судей.\n\n{c.name}\n{_dates(c)}, {c.city}\n\nОткликнуться: {_me()}",
                     try_now=False)


def _approver_emails(cj) -> list[str]:
    from apps.judging.models import REGIONAL_LEVELS
    if cj.level in REGIONAL_LEVELS:
        return chair_emails(cj.region)
    return sorted(g.user.email for g in grants.active().filter(role="rks_chair").select_related("user")
                  if g.user.email)


def onsite(a, reminder=False) -> None:
    to = _approver_emails(a.cj)
    if not to:
        return
    c = a.cj.competition
    head = "Напоминание: " if reminder else ""
    outbox.queue(to, f"{head}Замена на месте ждёт решения: {c.name}",
                 f"Главный судья поставил на место {a.judge} ({a.position})"
                 + (f" вместо {a.replaces.judge}" if a.replaces_id else "") + ".\n\n"
                 "Если за 14 дней замену не отклонить, она засчитается сама и пойдёт в книжку судьи.\n\n"
                 f"{_staff_url(a.cj)}")


def moved(a) -> None:
    if not a.judge.email:
        return
    c = a.cj.competition
    outbox.queue([a.judge.email], f"Перенос: {c.name}, новые даты {_dates(c)}",
                 f"Соревнование «{c.name}» перенесено на {_dates(c)}. Ваше назначение ({a.position}) сохранено, "
                 f"но его нужно подтвердить заново до {a.reply_by:%d.%m.%Y}.\n\n{_me()}")


def cancelled(a) -> None:
    if not a.judge.email:
        return
    c = a.cj.competition
    outbox.queue([a.judge.email], f"Отменено: {c.name}",
                 f"Соревнование «{c.name}» ({_dates(c)}) отменено. Назначение закрыто, пометок в личном деле нет.")
