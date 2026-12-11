"""Регистрация судьи, подтверждение кандидата регКС, проверка истории (ТЗ 4.5, 7.2, 7.3)."""

from django.contrib.auth import get_user_model
from django.db import transaction
from django.utils import timezone

from apps.accounts.services import grants
from apps.people.models import Person
from apps.people.services.linking import find_exact, queue_similar
from apps.people.services.matching import Who

from ..models import CategoryAward, Judge, PastCompetition


class RegistrationError(ValueError):
    pass


def person_for(user, last, first, middle, birth, sex="") -> Person:
    """Карточка человека для нового судьи: своя (если уже есть у учётной записи), найденная по точному
    совпадению ФИО и даты рождения (если она ещё ни к кому не привязана) или новая."""
    if user is not None and hasattr(user, "person"):
        return user.person
    found = find_exact(Who(last, first, middle, birth))
    if found and not found.user_id:
        if user is not None:
            found.user = user
            found.save(update_fields=["user"])
        return found
    person = Person.objects.create(last_name=last, first_name=first, middle_name=middle, birth_date=birth, sex=sex,
                                   user=user)
    queue_similar(person)
    return person


@transaction.atomic
def register(*, user=None, email, password=None, last, first, middle, birth, sex, region, workplace="", phone="",
             telegram="", specializations=(), public=True, category=None, category_date=None, document="", category_file=None, warecs_at=None,
             warecs_file=None, confirmed=True) -> Judge:
    """confirmed=False: новая учётная запись выключена, пока человек не откроет ссылку из письма
    (activate). До этого анкета не видна коллегии и войти нельзя."""
    User = get_user_model()
    email = email.strip().lower()
    if user is None:
        if User.objects.filter(username__iexact=email).exists() or User.objects.filter(email__iexact=email).exists():
            raise RegistrationError("Учётная запись с этим email уже есть. Войдите и нажмите «Стать судьёй» ещё раз.")
        user = User.objects.create_user(email, email=email, password=password, first_name=first, last_name=last,
                                        is_active=confirmed)
    person = person_for(user, last, first, middle, birth, sex)
    if hasattr(person, "judge"):
        raise RegistrationError("Вы уже зарегистрированы как судья.")
    judge = Judge.objects.create(person=person, region=region, workplace=workplace, email=email, phone=phone,
                                 telegram=telegram, specializations=list(specializations), public=public,
                                 consent_at=timezone.now(), warecs_at=warecs_at)
    if warecs_file:
        judge.warecs_file = warecs_file
        judge.save(update_fields=["warecs_file"])
    if category is not None:
        award = CategoryAward(judge=judge, category=category, date=category_date, document=document)
        if category_file:
            award.file = category_file
        award.save()
    grants.grant(user, "candidate", note="регистрация «Стать судьёй»")
    return judge


UNCONFIRMED_DAYS = 3   # неподтверждённая анкета «Стать судьёй» удаляется через столько дней


def unconfirmed(qs=None):
    """Анкеты, по которым так и не открыли ссылку из письма: учётная запись выключена и ни разу не входила."""
    qs = qs if qs is not None else Judge.objects.all()
    return qs.filter(status=Judge.Status.CANDIDATE, person__user__is_active=False,
                     person__user__last_login__isnull=True)


def drop_unconfirmed(now=None) -> str:
    """Удалить неподтверждённые анкеты старше UNCONFIRMED_DAYS: и анкету, и выключенную учётную запись.
    Карточка человека остаётся (могла быть найдена по ФИО), но больше ни к кому не привязана."""
    from datetime import timedelta

    limit = (now or timezone.now()) - timedelta(days=UNCONFIRMED_DAYS)
    stale = list(unconfirmed().filter(person__user__date_joined__lt=limit).select_related("person__user"))
    for judge in stale:
        user = judge.person.user
        with transaction.atomic():
            judge.delete()
            user.delete()
    return f"удалено неподтверждённых анкет: {len(stale)}"


@transaction.atomic
def confirm(judge: Judge, by) -> None:
    """Кандидат подтверждён: роль судьи, заявленная категория сверена."""
    judge.status = Judge.Status.ACTIVE
    judge.decided_by, judge.decided_at = by, timezone.now()
    judge.reject_reason = ""
    judge.save(update_fields=["status", "decided_by", "decided_at", "reject_reason"])
    judge.awards.filter(verified=False).update(verified=True, verified_by=by, verified_at=timezone.now())
    user = judge.person.user
    if user:
        for g in grants.active(user).filter(role="candidate"):
            grants.revoke(g, by=by, note="подтверждён судьёй")
        grants.grant(user, "judge", note=f"подтвердил {by}")


@transaction.atomic
def reject(judge: Judge, by, reason: str) -> None:
    judge.status = Judge.Status.REJECTED
    judge.reject_reason = reason.strip()[:255]
    judge.decided_by, judge.decided_at = by, timezone.now()
    judge.save(update_fields=["status", "reject_reason", "decided_by", "decided_at"])
    user = judge.person.user
    if user:
        for g in grants.active(user).filter(role__in=["candidate", "judge"]):
            grants.revoke(g, by=by, note=f"отклонён: {judge.reject_reason}")


def check_past(item: PastCompetition, by, *, ok: bool, comment="", level=None, kind=None, official=None) -> None:
    """Проверка прошлого старта регКС: подтвердить (можно исправить уровень, тип, «официальное») или вернуть."""
    if level:
        item.level = level
    if kind:
        item.kind = kind
    if official is not None:
        item.official = official
    item.status = PastCompetition.Status.CONFIRMED if ok else PastCompetition.Status.RETURNED
    item.comment = comment.strip()[:255]
    item.checked_by, item.checked_at = by, timezone.now()
    item.save()
