"""Эстафеты: представитель составляет команды из заявленных и подтверждает за час до старта; организатор видит составы."""

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from apps.accounts.roles import can_manage, is_federation_admin, is_organizer
from apps.competitions.models import Competition, CompetitionEvent

from .models import Entry, EntryRow
from .services import checks
from .services import relays as relay_service
from .views import _entry_for


def _staff(user, obj=None) -> bool:
    return is_federation_admin(user) or (is_organizer(user) and (obj is None or can_manage(user, obj)))


def _can_compose(entry: Entry) -> bool:
    """Эстафету составляет команда, которая подала предварительную заявку (не черновик, не отозвана и не отклонена)."""
    return entry.was_submitted and entry.status not in (Entry.Status.WITHDRAWN, Entry.Status.REJECTED,
                                                         Entry.Status.DRAFT)


@login_required
def relays(request, pk):
    entry = _entry_for(request, pk)
    staff = _staff(request.user, entry)
    now = timezone.now()
    items = []
    for event in relay_service.relay_events(entry.competition):
        legs = relay_service.squad(entry, event)
        items.append({
            "event": event, "legs": legs, "status": relay_service.status(entry, event),
            "athletes": relay_service.eligible(entry, event), "mixed": event.discipline.is_mixed,
            "deadline": relay_service.deadline(event), "open": relay_service.is_open(event, staff, now),
            "error": relay_service.squad_error(event, [r.athlete for r in legs if r]) if any(legs) else "",
        })
    return render(request, "entries/relays.html", {
        "entry": entry, "competition": entry.competition, "items": items, "can_compose": _can_compose(entry) or staff,
        "staff": staff})


def _event_for(entry: Entry, event_id: int) -> CompetitionEvent:
    event = get_object_or_404(CompetitionEvent.objects.select_related("discipline", "age_group"), pk=event_id,
                              competition=entry.competition)
    if not event.discipline.is_relay:
        raise PermissionDenied("Это не эстафета")
    return event


def _guard(request, entry: Entry, event: CompetitionEvent) -> None:
    staff = _staff(request.user, entry)
    if not (_can_compose(entry) or staff):
        raise PermissionDenied("Эстафету составляет команда с поданной заявкой")
    if not relay_service.is_open(event, staff):
        raise PermissionDenied("Состав можно менять до часа до старта эстафеты")


@login_required
@require_POST
def relay_save(request, pk, event_id):
    entry = _entry_for(request, pk)
    event = _event_for(entry, event_id)
    _guard(request, entry, event)
    allowed = {a.pk: a for a in relay_service.eligible(entry, event)}
    legs, error = [], ""
    for n in range(1, event.discipline.relay_size + 1):
        raw = request.POST.get(f"leg{n}", "")
        if not raw:
            continue
        athlete = allowed.get(int(raw)) if raw.isdecimal() else None
        if athlete is None:
            error = "Спортсмен не из заявленных в предварительной заявке или не подходит этой эстафете"
        elif athlete in legs:
            error = f"{athlete.full_name} указан в эстафете дважды"
        else:
            legs.append(athlete)
    if error:
        messages.error(request, error)
    else:
        relay_service.save(entry, event, legs)
        if request.POST.get("confirm"):
            problem = relay_service.confirm(entry, event)
            if problem:
                messages.error(request, problem)
            else:
                messages.success(request, "Состав подтверждён.")
        else:
            messages.success(request, "Состав сохранён. Подтвердите его до часа до старта эстафеты.")
    return redirect("entries:relays", pk=entry.pk)


@login_required
@require_POST
def relay_confirm(request, pk, event_id):
    entry = _entry_for(request, pk)
    event = _event_for(entry, event_id)
    _guard(request, entry, event)
    problem = relay_service.confirm(entry, event)
    messages.error(request, problem) if problem else messages.success(request, "Состав подтверждён.")
    return redirect("entries:relays", pk=entry.pk)


@login_required
@require_POST
def relay_clear(request, pk, event_id):
    entry = _entry_for(request, pk)
    event = _event_for(entry, event_id)
    _guard(request, entry, event)
    relay_service.clear(entry, event)
    messages.success(request, "Эстафетная команда убрана.")
    return redirect("entries:relays", pk=entry.pk)


@login_required
def competition_relays(request, competition_id):
    """Организатору: составы эстафет всех команд."""
    competition = get_object_or_404(Competition, pk=competition_id)
    if not _staff(request.user, competition):
        raise PermissionDenied("Только для организатора")
    entries = list(competition.entries.exclude(status__in=[Entry.Status.DRAFT, Entry.Status.WITHDRAWN,
                                                           Entry.Status.REJECTED]).select_related("organization")
                   .order_by("organization__name"))
    blocks = []
    for event in relay_service.relay_events(competition):
        squads = []
        for entry in entries:
            legs = relay_service.squad(entry, event)
            if any(legs):
                squads.append({"entry": entry, "legs": legs, "status": relay_service.status(entry, event)})
        blocks.append({"event": event, "squads": squads, "deadline": relay_service.deadline(event)})
    return render(request, "entries/competition_relays.html", {"competition": competition, "blocks": blocks})
