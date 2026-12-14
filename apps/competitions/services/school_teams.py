"""Спартакиада ДЮСШ: список команд-школ соревнования и приглашения школ по почте.

Представитель области выбирает отобравшиеся школы своей области, указывает городская она или районная и почту
представителя школы. На почту уходит ссылка: задать пароль и войти. После входа школа видит соревнование и подаёт
свою заявку (организация «Спортивная школа»). Секретарь и администратор федерации правят список всех областей.
"""

from django.contrib.auth import get_user_model
from django.db import transaction
from django.utils import timezone

from apps.accounts.models import Organization, Profile
from apps.accounts.roles import can_manage, is_organizer, user_organization

from ..models import Competition, CompetitionTeam


class TeamError(ValueError):
    pass


# --- права ---------------------------------------------------------------------


def editable_region_ids(user, competition: Competition) -> set[int] | None:
    """Какие области пользователь может править в списке команд. None — все (секретарь, администратор)."""
    if not competition.school_teams or not user.is_authenticated:
        return set()
    if is_organizer(user):
        return None if can_manage(user, competition) else set()
    org = user_organization(user)
    if org and org.kind == Organization.Kind.REGION_TEAM and org.region_id:
        return {org.region_id}
    return set()


def can_edit_team(region_ids: set[int] | None, region_id: int) -> bool:
    return region_ids is None or region_id in region_ids


# --- номера ----------------------------------------------------------------------


def numbering_key(region_order: int, region_name: str, category: str, created_id: int):
    """Порядок номеров как в протоколах спартакиады: области по порядку, в области сначала городские, потом районные."""
    return (region_order, region_name, 0 if category == CompetitionTeam.Category.CITY else 1, created_id)


def renumber(competition: Competition) -> None:
    """Номера 1, 2, 3… по областям. Пока список не закреплён (старт не опубликован), номера пересчитываются
    при каждом изменении; после публикации стартовых новые команды получают следующий свободный номер."""
    teams = list(competition.school_team_list.select_related("school__region"))
    if competition.start_published_at:
        top = max((t.number or 0 for t in teams), default=0)
        for t in teams:
            if not t.number:
                top += 1
                t.number = top
                t.save(update_fields=["number"])
        return
    teams.sort(key=lambda t: numbering_key(t.school.region.sort_order, t.school.region.name, t.category, t.pk))
    for i, t in enumerate(teams, 1):
        if t.number != i:
            t.number = i
            t.save(update_fields=["number"])
    competition._school_teams = None


# --- школа как организация ------------------------------------------------------------


def school_organization(school) -> Organization:
    """Организация, которая подаёт заявки за школу. Создаётся при первом приглашении."""
    if school.organization_id:
        return school.organization
    name = school.name
    if Organization.objects.filter(name=name).exists():
        name = f"{school.name} ({school.region.name})"
    org, _ = Organization.objects.get_or_create(
        name=name, defaults={"kind": Organization.Kind.SCHOOL, "region": school.region})
    school.organization = org
    school.save(update_fields=["organization"])
    return org


@transaction.atomic
def attach_user(email: str, org: Organization):
    """Учётная запись представителя школы по почте. Новая — без пароля (пароль задаётся по ссылке).
    Возвращает (пользователь, нужно ли задать пароль)."""
    email = email.strip().lower()
    User = get_user_model()
    user = User.objects.filter(email__iexact=email).first() or User.objects.filter(username__iexact=email).first()
    if user is None:
        user = User.objects.create_user(email, email=email)
        user.set_unusable_password()
        user.save()
    profile = Profile.objects.filter(user=user).first()
    if profile is None:
        Profile.objects.create(user=user, role=Profile.Role.REPRESENTATIVE, organization=org)
    elif profile.organization_id and profile.organization_id != org.pk:
        raise TeamError(f"{email} уже представитель «{profile.organization}». Укажите другую почту.")
    elif profile.role != Profile.Role.REPRESENTATIVE and not profile.organization_id:
        raise TeamError(f"{email} — учётная запись организатора, она не может подавать заявку школы.")
    elif not profile.organization_id:
        profile.organization = org
        profile.save()
    return user, not user.has_usable_password()


def invite_text(team: CompetitionTeam, link: str, needs_password: bool) -> tuple[str, str]:
    c = team.competition
    subject = f"Заявка школы на «{c.name}»"
    action = ("Задайте пароль по ссылке (действует 3 дня), войдите на портал" if needs_password
              else "Войдите на портал по ссылке")
    body = (f"{team.school.name} ({team.school.region}) отобралась на «{c.name}», "
            f"{c.start_date:%d.%m.%Y}, {c.city}.\n\n"
            f"{action} и подайте заявку школы: откройте соревнование и нажмите «Заявить».\n"
            f"Приём заявок до {timezone.localtime(c.entries_deadline):%d.%m.%Y %H:%M}.\n\n{link}\n\n"
            "В командный зачёт идут спортсмены с участием «к», не больше "
            f"{c.team_limit} от школы в виде.")
    return subject, body


def send_invite(team: CompetitionTeam, link_for) -> None:
    """Приглашение на почту школы. link_for(user, needs_password) строит ссылку (задать пароль или войти)."""
    from apps.jobs.services import outbox

    if not team.email:
        raise TeamError("Укажите почту представителя школы")
    org = school_organization(team.school)
    user, needs_password = attach_user(team.email, org)
    subject, body = invite_text(team, link_for(user, needs_password), needs_password)
    outbox.queue([team.email], subject, body)
    team.invited_at = timezone.now()
    team.save(update_fields=["invited_at"])


def team_org_ids(competition: Competition) -> set[int]:
    """Организации школ из списка: только их строки «к» идут в командный зачёт."""
    return {t.school.organization_id for t in competition.school_teams_by_school().values()
            if t.school.organization_id}
