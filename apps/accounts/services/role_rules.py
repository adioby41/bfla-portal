"""Правила ролей: охват, кто какую роль выдаёт, какие роли требуют второго фактора. Чистые функции."""

from datetime import date

R = "representative", "organizer", "admin", "candidate", "judge", "chief_judge", "chief_secretary", \
    "reg_chair", "rks_member", "rks_chair", "methodist"
(REPRESENTATIVE, ORGANIZER, ADMIN, CANDIDATE, JUDGE, CHIEF_JUDGE, CHIEF_SECRETARY,
 REG_CHAIR, RKS_MEMBER, RKS_CHAIR, METHODIST) = R

# Роли, которые были в портале до судейства: хранятся и в Profile.role до конца этапа 1
LEGACY = (REPRESENTATIVE, ORGANIZER, ADMIN)

# Охват роли: какое поле обязательно
SCOPE = {
    REPRESENTATIVE: "organization",
    REG_CHAIR: "region",
    CHIEF_JUDGE: "competition",
    CHIEF_SECRETARY: "competition",
}

# Роль, которая у охвата может быть только у одного человека: новая снимает прежнюю
SINGLE = (REG_CHAIR, RKS_CHAIR, CHIEF_JUDGE, CHIEF_SECRETARY)

# Без второго фактора эти роли не действуют (ТЗ, раздел 12, вопрос о входе)
NEEDS_2FA = (ADMIN, RKS_CHAIR, RKS_MEMBER, REG_CHAIR)

# Кто какие роли выдаёт (ТЗ 3.1). Администратор выдаёт любые.
GRANTS = {
    RKS_CHAIR: {REG_CHAIR, RKS_MEMBER, METHODIST, JUDGE, CHIEF_JUDGE, CHIEF_SECRETARY},
    REG_CHAIR: {JUDGE, CHIEF_JUDGE, CHIEF_SECRETARY},
}


def scope_field(role: str) -> str | None:
    return SCOPE.get(role)


def can_grant(actor_roles: set[str], role: str) -> bool:
    if ADMIN in actor_roles:
        return True
    return any(role in GRANTS.get(r, ()) for r in actor_roles)


def active_on(valid_from: date | None, valid_to: date | None, revoked: bool, day: date) -> bool:
    if revoked:
        return False
    return (valid_from is None or valid_from <= day) and (valid_to is None or day <= valid_to)
