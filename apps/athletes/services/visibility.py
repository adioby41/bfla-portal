"""Кого показывать публично: карточки без единого результата скрыты до первого результата (решение Димы 10.12.2026).

Такие карточки остаются в базе для заявок и видны администратору федерации, организаторам и представителям команд. Спортсмены из
World Athletics (есть ссылка на профиль WA или достижения на крупных стартах) показываются всегда, как и заявленные
на опубликованное соревнование: их фамилии уже в публичном стартовом, ссылка из стартового не должна вести в пустоту."""

from django.db.models import Exists, OuterRef, Q

from apps.accounts.roles import is_federation_admin, is_organizer, user_organization


def has_results_q() -> Q:
    """Условие для Athlete: есть хоть один результат (архив, портал, ЛР/СБ) или спортсмен из базы WA."""
    from apps.entries.models import EntryRow
    from apps.protocols.models import HeatEntry

    from ..models import Achievement, PersonalBest, ProtocolResult, SeasonBest

    pk = OuterRef("pk")
    return (Q(Exists(ProtocolResult.objects.filter(athlete=pk)))
            | Q(Exists(HeatEntry.objects.filter(athlete=pk).exclude(result="")))
            | Q(Exists(PersonalBest.objects.filter(athlete=pk)))
            | Q(Exists(SeasonBest.objects.filter(athlete=pk)))
            | Q(Exists(Achievement.objects.filter(athlete=pk)))
            | Q(Exists(EntryRow.objects.filter(athlete=pk, entry__competition__published=True,
                                              entry__competition__is_test=False)
                       .exclude(status__in=EntryRow.NOT_ENTERED)
                       .exclude(entry__status__in=["draft", "withdrawn", "rejected"])))
            | ~Q(wa_url=""))


def sees_all(user) -> bool:
    """Федерация, организаторы и представители команд (заявляют спортсменов) видят всех."""
    return is_federation_admin(user) or is_organizer(user) or user_organization(user) is not None


def public(qs, user):
    """Спортсмены, которых видит этот пользователь: гостю и обычным пользователям — только с результатами."""
    return qs if sees_all(user) else qs.filter(has_results_q())
