"""Общая таблица ролей: перенос из профиля, охват, кто кому выдаёт роль."""

import pytest
from django.contrib.auth import get_user_model

from apps.accounts.models import Organization, Profile, Region, RoleGrant
from apps.accounts.roles import is_federation_admin, is_organizer
from apps.accounts.services import grants
from apps.accounts.services import role_rules as rules


def user(name):
    return get_user_model().objects.create_user(name, password="x")


@pytest.mark.parametrize("actor,role,ok", [
    ({"admin"}, "rks_chair", True),
    ({"rks_chair"}, "reg_chair", True),
    ({"rks_chair"}, "admin", False),
    ({"reg_chair"}, "judge", True),
    ({"reg_chair"}, "reg_chair", False),
    ({"rks_member"}, "judge", False),
    ({"judge"}, "judge", False),
])
def test_can_grant(actor, role, ok):
    assert rules.can_grant(actor, role) is ok


def test_profile_role_mirrors_into_grants(db):
    u = user("sec")
    p = Profile.objects.create(user=u, role=Profile.Role.ORGANIZER)
    assert is_organizer(u) and not is_federation_admin(u)
    p.role = Profile.Role.ADMIN
    p.save()
    assert is_federation_admin(u)
    assert grants.active_roles(u) == {"admin"}
    assert RoleGrant.objects.filter(user=u, role="organizer", revoked_at__isnull=False).exists()
    p.role = Profile.Role.REPRESENTATIVE
    p.organization = Organization.objects.create(name="Клуб", kind="club")
    p.save()
    assert not is_organizer(u)
    assert grants.active(u).get().organization == p.organization


def test_regional_chair_is_single_per_region(db):
    region = Region.objects.first()
    admin, a, b = user("adm"), user("a"), user("b")
    Profile.objects.create(user=admin, role=Profile.Role.ADMIN)
    with pytest.raises(grants.GrantError):
        grants.grant(a, "reg_chair", by=admin)          # без региона нельзя
    grants.grant(a, "reg_chair", by=admin, region=region)
    grants.grant(b, "reg_chair", by=admin, region=region)
    assert not grants.has_role(a, "reg_chair") and grants.has_role(b, "reg_chair", region=region)


def test_grant_checks_who_grants(db):
    chair, member, j = user("ch"), user("m"), user("j")
    grants.grant(chair, "rks_chair")
    grants.grant(member, "rks_member", by=chair)
    with pytest.raises(grants.GrantError):
        grants.grant(j, "rks_member", by=member)
    with pytest.raises(grants.GrantError):
        grants.grant(j, "admin", by=chair)


def test_roles_screen(db, client):
    from django.urls import reverse
    region = Region.objects.first()
    admin, chair = user("adm"), user("chair")
    chair.email = "chair@example.org"
    chair.save()
    Profile.objects.create(user=admin, role=Profile.Role.ADMIN)
    client.force_login(chair)
    assert client.get(reverse("roles")).status_code == 403
    client.force_login(admin)
    page = client.get(reverse("roles")).content.decode()
    assert "Выдать роль" in page and 'value="admin"' not in page   # прежние роли меняются в профиле
    r = client.post(reverse("roles"), {"who": "chair@example.org", "role": "reg_chair", "region": region.pk})
    assert r.status_code == 302
    g = RoleGrant.objects.get(user=chair, role="reg_chair")
    assert g.region == region and g.granted_by == admin
    r = client.post(reverse("roles"), {"who": "nobody", "role": "judge"})
    assert "не найдена" in r.content.decode()
    client.post(reverse("roles_revoke", args=[g.pk]))
    assert not grants.has_role(chair, "reg_chair")
