"""Кто что видит и решает в реестре судей (ТЗ 3.2). Все проверки прав раздела идут отсюда."""

from apps.accounts.services.grants import active_roles, has_role
from apps.accounts.services import grants


def chair_region_ids(user) -> set[int]:
    if not user or not user.is_authenticated:
        return set()
    return set(grants.active(user).filter(role="reg_chair").values_list("region_id", flat=True))


def is_republic(user) -> bool:
    """Председатель РКС или администратор: всё по судьям республики."""
    return bool(user and user.is_authenticated and (user.is_superuser or has_role(user, "rks_chair", "admin")))


def can_review(user, judge) -> bool:
    """Подтвердить кандидата, проверить историю, править карточку: регКС своего региона, РКС, админ."""
    return is_republic(user) or judge.region_id in chair_region_ids(user)


def can_see_private(user, judge) -> bool:
    """Дата рождения, контакты, документы, личное дело: сам судья, его регКС, РКС (включая членов), админ."""
    if not user or not user.is_authenticated:
        return False
    if judge.person.user_id == user.pk:
        return True
    return can_review(user, judge) or "rks_member" in active_roles(user)


def reviewable(user, qs):
    """Судьи, которых пользователь может подтверждать."""
    if is_republic(user):
        return qs
    return qs.filter(region_id__in=chair_region_ids(user))


def can_open_review(user) -> bool:
    return is_republic(user) or bool(chair_region_ids(user))
