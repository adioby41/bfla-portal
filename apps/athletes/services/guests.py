"""Участники соревнований без заявок, которых не было в базе (участники без карточки), → база федерации.

Сами в базу они не попадают: из онлайна приходят только фамилия, имя, иногда год и команда. Администратор федерации
проверяет каждого во вкладке «Правки → Из онлайна»:
- «Это спортсмен из базы»: старты участника переходят к найденному, участник без карточки удаляется;
- «Добавить в базу»: нужны полная дата рождения (совпадающая с годом из протокола) и принадлежность; если в базе
  уже есть то же ФИО с той же датой, создать нельзя, только связать; похожего нужно явно отметить «это другой»;
- «Не переносить»: участник остаётся без карточки и уходит из очереди."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from django.db import transaction
from django.db.models import Count, Q
from django.utils import timezone

from apps.accounts.models import Region

from ..models import Athlete
from .athletes_db import link_coaches
from .new_athletes import find_matches, norm


class GuestError(ValueError):
    """Перенос не сделан: текст для администратора."""


def queue(competition_id: int | None = None):
    """Кого проверить: участники без карточки со стартами, кроме отложенных «не переносить»;
    с competition_id — только участники этого соревнования."""
    query = (Athlete.objects.filter(status=Athlete.Status.GUEST, guest_skipped_at__isnull=True)
             .exclude(entry_rows__event__discipline__group="relay"))     # команды эстафет без заявок
    if competition_id:
        query = query.filter(entry_rows__entry__competition_id=competition_id)
    # старты тестовых соревнований не считаются: из них в базу никого не переносим
    real = Q(entry_rows__entry__competition__is_test=False)
    return query.annotate(n_starts=Count("entry_rows", filter=real, distinct=True)).filter(n_starts__gt=0).order_by(
        "last_name", "first_name")


def competitions_in_queue():
    """Соревнования, из которых есть кого проверить: для фильтра."""
    from apps.competitions.models import Competition

    return (Competition.objects.filter(entries__rows__athlete__in=queue().values("pk")).distinct()
            .order_by("-start_date"))


def exact_match(guest: Athlete) -> Athlete | None:
    """Единственный спортсмен базы с тем же ФИО и годом рождения: его можно связать без ручной проверки."""
    if guest.birth_year is None:
        return None
    strong = [c.athlete for c in candidates(guest) if c.strong]
    return strong[0] if len(strong) == 1 else None


def link_all(guests) -> tuple[int, list[str]]:
    """Связать всех, у кого точное совпадение. Возвращает (связано, кто не связан и почему)."""
    linked, problems = 0, []
    for guest in guests:
        athlete = exact_match(guest)
        if athlete is None:
            continue
        try:
            link(guest, athlete)
            linked += 1
        except GuestError as exc:
            problems.append(f"{guest.full_name}: {exc}")
    return linked, problems


def skip_all(guests) -> int:
    n = 0
    for guest in guests:
        skip(guest)
        n += 1
    return n


@dataclass
class Candidate:
    athlete: Athlete
    note: str
    strong: bool


def candidates(guest: Athlete) -> list[Candidate]:
    """Похожие спортсмены из базы: то же ФИО (год рядом или не известен), та же фамилия с похожим именем."""
    last, first = norm(guest.last_name), norm(guest.first_name)
    year = guest.birth_year
    query = (Athlete.objects.exclude(status__in=[Athlete.Status.GUEST, Athlete.Status.ARCHIVED])
             .filter(sex=guest.sex).filter(Q(last_name__iexact=guest.last_name)
                                           | Q(last_name__istartswith=guest.last_name[:4]))
             .select_related("region"))
    out = []
    for a in query:
        same_name = (norm(a.last_name), norm(a.first_name)) == (last, first)
        same_last = norm(a.last_name) == last
        year_ok = year is None or a.birth_date.year == year
        if same_name and year_ok:
            out.append(Candidate(a, "то же ФИО" + (" и год рождения" if year else ""), True))
        elif same_name:
            out.append(Candidate(a, f"то же ФИО, но год рождения {a.birth_date.year}, а в протоколе {year}", False))
        elif same_last and year_ok and first and norm(a.first_name)[:3] == first[:3]:
            out.append(Candidate(a, "та же фамилия и похожее имя", False))
    out.sort(key=lambda c: (not c.strong, c.athlete.last_name, c.athlete.first_name))
    return out[:8]


def teams(guest: Athlete) -> list[str]:
    return sorted({t for t in guest.entry_rows.values_list("team", flat=True) if t})


def starts(guest: Athlete):
    return (guest.entry_rows.select_related("event__discipline", "event__age_group", "entry__competition")
            .order_by("-entry__competition__start_date"))


@transaction.atomic
def link(guest: Athlete, athlete: Athlete) -> int:
    """Участник без карточки это спортсмен из базы: его строки и записи забегов переходят к спортсмену."""
    from apps.entries.models import EntryRow
    from apps.protocols.models import HeatEntry

    if not guest.is_guest:
        raise GuestError("Этот участник уже в базе.")
    if athlete.is_guest or athlete.status == Athlete.Status.ARCHIVED:
        raise GuestError("Связать можно только со спортсменом из базы.")
    if athlete.sex != guest.sex:
        raise GuestError("У спортсмена из базы другой пол.")
    rows = list(guest.entry_rows.all())
    clash = EntryRow.objects.filter(athlete=athlete, event_id__in=[r.event_id for r in rows]).first()
    if clash is not None:
        raise GuestError(f"{athlete.full_name} уже стоит в виде «{clash.event.short_label}» этого же соревнования: "
                         "сначала уберите лишнего участника на странице «Участники».")
    EntryRow.objects.filter(athlete=guest).update(athlete=athlete)
    HeatEntry.objects.filter(athlete=guest).update(athlete=athlete, updated_at=timezone.now())  # новая версия кеша результатов
    moved = len(rows)
    guest.delete()
    _sync_results({r.event_id for r in rows}, athlete)
    return moved


def _sync_results(event_ids, athlete: Athlete) -> None:
    """После переноса в базу: разряды спортсмена в этих видах заново (принадлежность могла смениться
    с «Без принадлежности» на область) и утверждённые результаты → в карточку (ЛР/СБ).
    Пока он был без карточки, перенос его пропускал."""
    from apps.competitions.models import CompetitionEvent
    from apps.protocols.models import HeatEntry
    from apps.protocols.services.results_apply import _assign_ranks

    from .portal_results import sync_event_safely

    events = CompetitionEvent.objects.filter(pk__in=event_ids).select_related("discipline", "age_group", "competition")
    for event in events:
        items = list(HeatEntry.objects.filter(heat__event=event, athlete=athlete).select_related("athlete__region"))
        before = {i.pk: i.rank for i in items}
        _assign_ranks(event, items)
        for i in items:
            if i.rank != before[i.pk]:
                i.save(update_fields=["rank"])
        transaction.on_commit(lambda e=event: sync_event_safely(e))


@transaction.atomic
def promote(guest: Athlete, *, birth_date: date | None, region: Region | None, middle_name: str = "",
            last_name_lat: str = "", first_name_lat: str = "", coaches_text: str = "",
            confirm_different: bool = False) -> Athlete:
    """Участник без карточки становится спортсменом базы (та же запись: его старты остаются при нём)."""
    if not guest.is_guest:
        raise GuestError("Этот участник уже в базе.")
    if birth_date is None:
        raise GuestError("Нужна полная дата рождения: по одному году спортсмена в базу не заносим.")
    if not (1920 <= birth_date.year <= timezone.localdate().year):
        raise GuestError("Дата рождения вне разумных границ.")
    if guest.birth_year and guest.birth_year != birth_date.year:
        raise GuestError(f"В протоколе год рождения {guest.birth_year}, а введена дата {birth_date:%d.%m.%Y}. "
                         "Проверьте: если ошибка в протоколе, исправьте год у участника на странице «Участники».")
    if region is None:
        raise GuestError("Выберите принадлежность: область, г.Минск или страну.")
    matches = [m for m in find_matches(guest.last_name, guest.first_name, birth_date) if m.athlete.pk != guest.pk]
    exact = next((m for m in matches if m.kind == "exact"), None)
    if exact is not None:
        raise GuestError(f"В базе уже есть {exact.athlete.full_name}, {exact.athlete.birth_date:%d.%m.%Y}: "
                         "не создавайте второго, нажмите «Это он» у найденного.")
    if [m for m in matches if m.kind == "similar"] and not confirm_different:
        raise GuestError("В базе есть похожий спортсмен (см. список). Если это точно другой человек, отметьте "
                         "«Проверил: это другой человек» и добавьте снова.")
    guest.status = Athlete.Status.ACTIVE
    guest.birth_date = birth_date
    guest.region = region
    guest.middle_name = middle_name.strip()[:100]
    guest.last_name_lat = last_name_lat.strip()[:100]
    guest.first_name_lat = first_name_lat.strip()[:100]
    guest.coaches_text = coaches_text.strip()[:255]
    guest.save()
    if guest.coaches_text:
        link_coaches(guest)
    _sync_results(set(guest.entry_rows.values_list("event_id", flat=True)), guest)
    return guest


def skip(guest: Athlete) -> None:
    guest.guest_skipped_at = timezone.now()
    guest.save(update_fields=["guest_skipped_at"])
