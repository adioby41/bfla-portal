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


def hidden_qs():
    """Карточки без единого результата (обратное has_results_q). Записано через NOT EXISTS по каждой таблице:
    так Postgres считает анти-соединения целиком (десятки мс на всю базу), а не проверяет подзапросы на каждую карточку."""
    from apps.entries.models import EntryRow
    from apps.protocols.models import HeatEntry

    from ..models import Achievement, Athlete, PersonalBest, ProtocolResult, SeasonBest

    pk = OuterRef("pk")
    return Athlete.objects.filter(
        ~Exists(ProtocolResult.objects.filter(athlete=pk)),
        ~Exists(HeatEntry.objects.filter(athlete=pk).exclude(result="")),
        ~Exists(PersonalBest.objects.filter(athlete=pk)),
        ~Exists(SeasonBest.objects.filter(athlete=pk)),
        ~Exists(Achievement.objects.filter(athlete=pk)),
        ~Exists(EntryRow.objects.filter(athlete=pk, entry__competition__published=True, entry__competition__is_test=False)
                .exclude(status__in=EntryRow.NOT_ENTERED)
                .exclude(entry__status__in=["draft", "withdrawn", "rejected"])),
        wa_url="")


def sees_all(user) -> bool:
    """Федерация, организаторы и представители команд (заявляют спортсменов) видят всех."""
    return is_federation_admin(user) or is_organizer(user) or user_organization(user) is not None


def public_q() -> Q:
    """То же условие, что has_results_q, но быстрое на всей базе: «не среди карточек без результатов».
    Postgres один раз считает скрытых анти-соединением и сверяет с ними по хешу; has_results_q с семью EXISTS через ИЛИ
    он проверяет подзапросами на каждую из десятков тысяч карточек (сотни мс на каждый показ реестра)."""
    return ~Q(pk__in=hidden_qs().values("pk"))


def public(qs, user, whole_base: bool = False):
    """Спортсмены, которых видит этот пользователь: гостю и обычным пользователям — только с результатами.
    whole_base: выборка по всей базе (реестр) — проверка через public_q; на коротких списках (тренер, учреждение)
    дешевле проверить подзапросами только их."""
    if sees_all(user):
        return qs
    return qs.filter(public_q() if whole_base else has_results_q())
