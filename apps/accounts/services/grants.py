"""Выдача и снятие ролей. Все проверки прав в портале идут через active_roles и has_role."""

from django.db import transaction
from django.utils import timezone

from ..models import Profile, RoleGrant
from . import role_rules as rules


def active(user=None):
    today = timezone.localdate()
    qs = RoleGrant.objects.filter(revoked_at__isnull=True).exclude(valid_from__gt=today).exclude(valid_to__lt=today)
    return qs.filter(user=user) if user is not None else qs


def _gated(user) -> tuple[str, ...]:
    """Роли, которые сейчас не действуют: требование второго фактора включено, а код в этом входе не введён."""
    from django.conf import settings
    if getattr(settings, "TWO_FACTOR_ENFORCE", False) and getattr(user, "two_factor_ok", True) is False:
        return rules.NEEDS_2FA
    return ()


def active_roles(user) -> set[str]:
    if not user or not user.is_authenticated:
        return set()
    return set(active(user).values_list("role", flat=True)) - set(_gated(user))


def has_role(user, *roles, region=None, competition=None) -> bool:
    if not user or not user.is_authenticated:
        return False
    roles = [r for r in roles if r not in _gated(user)]
    if not roles:
        return False
    qs = active(user).filter(role__in=roles)
    if region is not None:
        qs = qs.filter(region=region)
    if competition is not None:
        qs = qs.filter(competition=competition)
    return qs.exists()


class GrantError(ValueError):
    pass


@transaction.atomic
def grant(user, role, *, by=None, region=None, organization=None, competition=None, valid_from=None,
          valid_to=None, note="") -> RoleGrant:
    field = rules.scope_field(role)
    scope = {"region": region, "organization": organization, "competition": competition}
    if field and scope[field] is None:
        raise GrantError(f"Для роли «{RoleGrant.Role(role).label}» нужно указать охват")
    if by is not None and not by.is_superuser and not rules.can_grant(active_roles(by), role):
        raise GrantError("Эту роль вы выдать не можете")
    same = active().filter(role=role, **{k: v for k, v in scope.items() if k == field})
    if role in rules.SINGLE:
        for old in same.exclude(user=user):
            revoke(old, by=by, note=f"заменён: {user}")
    existing = same.filter(user=user).first() if field else active(user).filter(role=role).first()
    if existing:
        return existing
    return RoleGrant.objects.create(user=user, role=role, region=region, organization=organization,
                                    competition=competition, valid_from=valid_from or timezone.localdate(),
                                    valid_to=valid_to, granted_by=by, note=note)


def revoke(g: RoleGrant, *, by=None, note="") -> None:
    g.revoked_at = timezone.now()
    g.revoked_by = by
    if note:
        g.note = (g.note + "; " if g.note else "") + note
    g.save(update_fields=["revoked_at", "revoked_by", "note"])


@transaction.atomic
def sync_profile(profile: Profile) -> None:
    """Profile.role остаётся до конца этапа 1 (на случай отката). Пока он есть, таблица ролей повторяет его."""
    user, role = profile.user, profile.role
    for g in active(user).filter(role__in=rules.LEGACY):
        keep = g.role == role and (role != rules.REPRESENTATIVE or g.organization_id == profile.organization_id)
        if not keep:
            revoke(g, note="изменено в профиле")
    if role == rules.REPRESENTATIVE and not profile.organization_id:
        return
    if not active(user).filter(role=role).exists():
        RoleGrant.objects.create(user=user, role=role, organization=profile.organization
                                 if role == rules.REPRESENTATIVE else None, note="из профиля портала")
