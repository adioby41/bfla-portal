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


def competition_of(obj):
    """Соревнование, к которому относится объект: само соревнование, вид, забег, заявка, запись забега."""
    for _ in range(4):
        if obj is None or hasattr(obj, "secretaries"):
            return obj
        for name in ("competition", "event", "heat", "entry"):
            if hasattr(obj, name):
                obj = getattr(obj, name)
                break
        else:
            return None
    return None


def allowed_secretary(admin: bool, organizer: bool, user_id, secretary_ids) -> bool:
    """Чистое правило допуска. Администратор федерации работает везде. Пока у соревнования секретари
    не назначены, его ведёт любой организатор; когда назначены, только они."""
    if admin:
        return True
    if not organizer:
        return False
    secretary_ids = set(secretary_ids)
    return not secretary_ids or user_id in secretary_ids


def can_manage(user, obj) -> bool:
    """Может ли пользователь вести это соревнование как секретарь (заявки, старт, результаты, Lynx)."""
    if not is_organizer(user):
        return False
    if is_federation_admin(user):
        return True
    competition = competition_of(obj)
    if competition is None:
        return True
    return allowed_secretary(False, True, user.pk, competition.secretaries.values_list("pk", flat=True))


def managed_competitions(user, queryset):
    """Соревнования, которые организатор видит в кабинете: свои и те, где секретари не назначены."""
    if is_federation_admin(user):
        return queryset
    from django.db.models import Q

    return queryset.filter(Q(secretaries=user) | Q(secretaries__isnull=True)).distinct()
