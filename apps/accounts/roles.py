"""Права по ролям. Представитель видит только свою организацию, организатор видит всё."""

from .models import Organization, Profile


def _profile(user) -> Profile | None:
    if not user.is_authenticated:
        return None
    try:
        return user.profile
    except Profile.DoesNotExist:
        return None


def is_organizer(user) -> bool:
    if not user.is_authenticated:
        return False
    if user.is_superuser:
        return True
    profile = _profile(user)
    return bool(profile and profile.role in (Profile.Role.ORGANIZER, Profile.Role.ADMIN))


def is_federation_admin(user) -> bool:
    """Администратор федерации: принимает правки спортсменов, ведёт справочники."""
    if not user.is_authenticated:
        return False
    if user.is_superuser:
        return True
    profile = _profile(user)
    return bool(profile and profile.role == Profile.Role.ADMIN)


def user_organization(user) -> Organization | None:
    profile = _profile(user)
    return profile.organization if profile else None
