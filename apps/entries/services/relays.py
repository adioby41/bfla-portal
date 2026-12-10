"""Эстафетные команды: представитель составляет из заявленных в предварительной заявке и подтверждает за час до старта.

Эстафета не входит в предварительную заявку. Состав хранится строками заявки (по одной на этап, relay_leg 1-4),
пока не подтверждён, строки в статусе «Не отправлена» и в старт не попадают."""

from datetime import timedelta

from django.db import transaction
from django.utils import timezone

from apps.athletes.models import Athlete
from apps.competitions.models import CompetitionEvent

from ..models import Entry, EntryRow
from . import checks
from . import validation as v

CONFIRM_BEFORE = timedelta(hours=1)
SIZE = v.RELAY_SIZE


def relay_events(competition) -> list[CompetitionEvent]:
    return [e for e in competition.events.select_related("discipline", "age_group")
            .order_by("start_at", "discipline__sort_order", "age_group__category") if e.discipline.is_relay]


def deadline(event: CompetitionEvent):
    """Подтвердить состав можно до часа до старта эстафеты."""
    return event.start_at - CONFIRM_BEFORE if event.start_at else None


def is_open(event: CompetitionEvent, staff: bool, now=None) -> bool:
    """Представитель до часа до старта, организатор и администратор всегда."""
    if staff:
        return True
    limit = deadline(event)
    return limit is None or (now or timezone.now()) < limit


def pool(entry: Entry):
    """Спортсмены, заявленные в предварительной заявке команды (не считая самих эстафет)."""
    ids = (entry.active_rows().exclude(event__discipline__group="relay").exclude(status=EntryRow.Status.DRAFT)
           .values_list("athlete_id", flat=True))
    return Athlete.objects.filter(pk__in=set(ids)).select_related("region").order_by("last_name", "first_name")


def eligible(entry: Entry, event: CompetitionEvent) -> list[Athlete]:
    group = checks.age_group_info(event.age_group)
    year = entry.competition.start_date.year
    return [a for a in pool(entry) if (event.sex == "X" or a.sex == event.sex)
            and v.age_participations(a.birth_date, group, year, entry.competition.team_scoring)[0]]


def squad(entry: Entry, event: CompetitionEvent) -> list[EntryRow | None]:
    rows = list(entry.active_rows().filter(event=event, relay_leg__isnull=False).select_related("athlete"))
    return [next((r for r in rows if r.relay_leg == n), None) for n in range(1, event.discipline.relay_size + 1)]


def status(entry: Entry, event: CompetitionEvent) -> str:
    """none: состава нет, draft: составлен, не подтверждён, confirmed: подтверждён."""
    rows = [r for r in squad(entry, event) if r]
    if not rows:
        return "none"
    return "draft" if any(r.status == EntryRow.Status.DRAFT for r in rows) else "confirmed"


def squad_error(event: CompetitionEvent, athletes: list[Athlete]) -> str:
    """Что не так с составом: ровно 4 разных человека (в шведской 600+400+200 — 3), у смешанной 2 мужчины и 2 женщины."""
    size = event.discipline.relay_size
    if len({a.pk for a in athletes}) != size:
        return f"В эстафете {size} человека, сейчас {len(athletes)}"
    if event.sex == "X" and sum(a.sex == "M" for a in athletes) != 2:
        return "Смешанная эстафета: 2 мужчины и 2 женщины"
    return ""


def save(entry: Entry, event: CompetitionEvent, athletes: list[Athlete]) -> None:
    """Сохраняет состав как черновик: подтвердить нужно отдельно."""
    with transaction.atomic():
        entry.rows.filter(event=event).delete()
        for n, athlete in enumerate(athletes, 1):
            EntryRow.objects.create(
                entry=entry, athlete=athlete, event=event, relay_team=1, relay_leg=n,
                participation=EntryRow.Participation.TEAM if checks.entry_can_team(entry)
                else EntryRow.Participation.PERSONAL,
                status=EntryRow.Status.DRAFT)


def confirm(entry: Entry, event: CompetitionEvent) -> str:
    """Подтверждает полный и верный состав. Возвращает ошибку или пустую строку."""
    rows = [r for r in squad(entry, event) if r]
    error = squad_error(event, [r.athlete for r in rows])
    if error:
        return error
    entry.rows.filter(event=event).update(status=EntryRow.Status.PENDING)
    return ""


def clear(entry: Entry, event: CompetitionEvent) -> None:
    entry.rows.filter(event=event).delete()
