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
    """Судьи, которых пользователь может подтверждать. Анкеты без подтверждённой почты коллегии не видны."""
    qs = qs.exclude(person__user__is_active=False)
    if is_republic(user):
        return qs
    return qs.filter(region_id__in=chair_region_ids(user))


def can_open_review(user) -> bool:
    return is_republic(user) or bool(chair_region_ids(user))


# ───────────── Этап 2: соревнования и назначения (ТЗ 3.2, 5.2) ─────────────

def region_has_chair(region_id) -> bool:
    return grants.active().filter(role="reg_chair", region_id=region_id).exists()


def is_chief(user, cj) -> bool:
    """Главный судья или главный секретарь этого соревнования."""
    if not user or not user.is_authenticated:
        return False
    return grants.active(user).filter(role__in=("chief_judge", "chief_secretary"),
                                      competition_id=cj.competition_id).exists()


def _rks_chair(user) -> bool:
    return bool(user and user.is_authenticated and (user.is_superuser or has_role(user, "rks_chair")))


def can_approve(user, cj) -> bool:
    """Утвердить состав: областные и районные регКС региона, остальные председатель РКС.
    Пока в регионе нет председателя регКС, областные утверждает председатель РКС (решение Димы 06.12.2026)."""
    if cj.regional:
        if cj.region_id in chair_region_ids(user):
            return True
        return _rks_chair(user) and not region_has_chair(cj.region_id)
    return _rks_chair(user)


def can_setup(user, cj=None, region_id=None, regional=True) -> bool:
    """Судейские поля, потребность, набор, назначение ГС: регКС региона, член РКС (республиканские), РКС все."""
    if cj is not None:
        region_id, regional = cj.region_id, cj.regional
    if not user or not user.is_authenticated:
        return False
    if _rks_chair(user) or region_id in chair_region_ids(user):
        return True
    return not regional and "rks_member" in active_roles(user)


def can_propose(user, cj) -> bool:
    """Предложить состав и открыть или закрыть набор: ГС и ГСС своего соревнования и все, кто его настраивает."""
    return is_chief(user, cj) or can_setup(user, cj)


def can_mark(user, cj) -> bool:
    """Отметить факт работы и отзыв: ГС и ГСС. Если ГС не назначен, тот, кто утверждает состав."""
    if is_chief(user, cj):
        return True
    has_chief = grants.active().filter(role="chief_judge", competition_id=cj.competition_id).exists()
    return not has_chief and can_approve(user, cj)


def judge_sees(judge, cj) -> bool:
    """Доска набора: областные и районные старты только судьям своего региона."""
    return cj.on_board and (not cj.regional or judge.region_id == cj.region_id)


def can_remove_note(user, note) -> bool:
    """Снять пометку (ТЗ 3.2): «не явился» ГС своего соревнования, регКС региона, РКС; остальные регКС и РКС.
    Отзывы ГС и неаттестацию здесь не снимают."""
    if note.kind in ("review", "failed_att"):
        return False
    if can_review(user, note.judge):
        return True
    if note.kind == "no_show" and note.competition_id:
        cj = getattr(note.competition, "judging", None)
        return bool(cj and is_chief(user, cj))
    return False
