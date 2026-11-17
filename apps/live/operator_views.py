"""Операторы ввода: вход по PIN, список своих видов, ввод результатов с телефона или планшета.

Секретарь соревнования (вход на портал) попадает сюда без PIN и видит все виды."""

from __future__ import annotations

from django.core.cache import cache
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from apps.accounts.roles import can_manage
from apps.competitions.models import Competition
from apps.protocols.models import Heat, HeatEntry
from apps.protocols.services import results_apply

from .models import Operator
from .services import board, operator_input

PIN_TRIES = 10                 # неверных PIN с одного адреса
PIN_WINDOW = 15 * 60           # за 15 минут, потом пауза


def _session_key(competition_id: int) -> str:
    return f"operator-{competition_id}"


def _who(request, competition: Competition):
    """Кто вводит: секретарь (вход на портал) или оператор по PIN. None: нужно войти."""
    if can_manage(request.user, competition):
        return "secretary"
    saved = request.session.get(_session_key(competition.pk))
    if not isinstance(saved, list) or len(saved) != 2:
        return None
    operator = Operator.objects.filter(pk=saved[0], competition=competition).first()
    # новый PIN или отключение оператора сразу закрывают уже открытые сессии
    if operator is None or operator.pin != saved[1] or not operator.usable():
        request.session.pop(_session_key(competition.pk), None)
        return None
    return operator


def _events(who, competition):
    events = competition.events if who == "secretary" else who.allowed_events()
    return events.select_related("discipline", "age_group").order_by("start_at", "discipline__sort_order", "pk")


def _client_ip(request) -> str:
    forwarded = request.META.get("HTTP_X_FORWARDED_FOR", "")
    return forwarded.split(",")[0].strip() or request.META.get("REMOTE_ADDR", "")


def login(request, pk):
    competition = get_object_or_404(Competition, pk=pk)
    if _who(request, competition):
        return redirect("live:op_home", pk=pk)
    error = ""
    if request.method == "POST":
        key = f"op-pin-fail:{pk}:{_client_ip(request)}"
        fails = cache.get(key, 0)
        pin = "".join(ch for ch in request.POST.get("pin", "") if ch.isdecimal())
        if fails >= PIN_TRIES:
            error = "Слишком много неверных PIN. Подождите 15 минут или спросите PIN у секретаря."
        else:
            operator = Operator.objects.filter(competition=competition, pin=pin).first() if len(pin) == 6 else None
            if operator is not None and operator.usable():
                cache.delete(key)
                request.session[_session_key(pk)] = [operator.pk, operator.pin]
                operator.last_seen_at = timezone.now()
                operator.save(update_fields=["last_seen_at"])
                return redirect("live:op_home", pk=pk)
            cache.set(key, fails + 1, PIN_WINDOW)
            error = ("Этот PIN отключён или соревнование уже закончилось." if operator is not None
                     else "Неверный PIN.")
    return render(request, "live/op_login.html", {"competition": competition, "error": error})


@require_POST
def logout(request, pk):
    request.session.pop(_session_key(pk), None)
    return redirect("live:op_login", pk=pk)


def home(request, pk):
    competition = get_object_or_404(Competition, pk=pk)
    who = _who(request, competition)
    if who is None:
        return redirect("live:op_login", pk=pk)
    days = board.schedule(competition)
    status = {(i["event"].pk, i["round"]): i for items in days.values() for i in items}
    rows = []
    for event in _events(who, competition):
        rounds = sorted(set(event.heats.values_list("round", flat=True)))
        labels = [status.get((event.pk, r), {}).get("status_label", "") for r in rounds]
        rows.append({"event": event, "count": HeatEntry.objects.filter(heat__event=event).values("entry_row").count(),
                     "status": next((l for l in labels if l), "Нет старта")})
    return render(request, "live/op_home.html", {"competition": competition, "who": who, "rows": rows})


def _context(competition, who, event, round_no: int | None):
    heats = list(event.heats.prefetch_related("entries__athlete", "entries__entry_row").order_by("round", "number"))
    rounds = sorted({h.round for h in heats})
    if round_no not in rounds:
        round_no = rounds[-1] if rounds else None
    in_round = [h for h in heats if h.round == round_no]
    group = event.discipline.group
    for heat in in_round:
        heat.items = sorted(heat.entries.all(), key=lambda i: i.position)
        for item in heat.items:
            item.seen = results_apply.fingerprint(item)
            item.time_text = operator_input.shown_time(item)
            item.team = item.entry_row.affiliation(competition)
            if group in operator_input.HORIZONTAL:
                have = item.attempts if isinstance(item.attempts, list) else []
                item.slots = [(n, have[n - 1] if n <= len(have) and isinstance(have[n - 1], dict) else {})
                              for n in range(1, 7)]
        heat.wind_value = next((i.wind for i in heat.items if i.wind is not None), None)
    heights = operator_input.event_heights(event) if group == "jump_v" else []
    if group == "jump_v":
        for heat in in_round:
            for item in heat.items:
                cells = item.attempts if isinstance(item.attempts, dict) else {}
                item.cells = [(h, cells.get(h, "")) for h in heights]
    names = {Heat.Round.HEATS: "Забеги / квалификация", Heat.Round.SEMI: "Полуфинал", Heat.Round.FINAL: "Финал"}
    return {"competition": competition, "who": who, "event": event, "heats": in_round, "round_no": round_no,
            "rounds": [(r, names.get(r, str(r))) for r in rounds], "group": group,
            "is_track": group in operator_input.TRACK, "is_vertical": group == "jump_v",
            "is_horizontal": group in operator_input.HORIZONTAL, "heights": heights,
            "wind": operator_input.wind_needed(event), "statuses": HeatEntry.Status.choices,
            "cells": operator_input.VERTICAL_CELLS,
            "locked": round_no is not None and operator_input.round_locked(event, round_no)}


def _event_for(request, pk, event_id):
    competition = get_object_or_404(Competition, pk=pk)
    who = _who(request, competition)
    if who is None:
        return competition, None, None
    event = _events(who, competition).filter(pk=event_id).first()
    if event is None:
        raise Http404("Этот вид оператору не выдан")
    return competition, who, event


def event_page(request, pk, event_id):
    competition, who, event = _event_for(request, pk, event_id)
    if who is None:
        return redirect("live:op_login", pk=pk)
    round_no = request.GET.get("round", "")
    context = _context(competition, who, event, int(round_no) if round_no.isdecimal() else None)
    return render(request, "live/op_event.html", context)


def _saved(request, competition, who, event, round_no, message, ok=True):
    context = _context(competition, who, event, round_no)
    context.update({"message": message, "ok": ok})
    return render(request, "live/_op_body.html", context)


@require_POST
def save_heat(request, pk, event_id, heat_id):
    competition, who, event = _event_for(request, pk, event_id)
    if who is None:
        return HttpResponse("Вход по PIN истёк, обновите страницу", status=403)
    heat = get_object_or_404(Heat.objects.prefetch_related("entries"), pk=heat_id, event=event)
    try:
        conflicts = operator_input.save_heat(event, heat, request.POST)
    except operator_input.Locked:
        return _saved(request, competition, who, event, heat.round, "Секретарь уже утвердил этот круг: изменить "
                                                                    "можно только через секретаря.", ok=False)
    return _saved(request, competition, who, event, heat.round, *_message(heat.label, conflicts))


@require_POST
def save_item(request, pk, event_id, item_id):
    competition, who, event = _event_for(request, pk, event_id)
    if who is None:
        return HttpResponse("Вход по PIN истёк, обновите страницу", status=403)
    item = get_object_or_404(HeatEntry.objects.select_related("heat", "athlete"), pk=item_id, heat__event=event)
    try:
        conflicts = operator_input.save_item(event, item, request.POST)
    except operator_input.Locked:
        return _saved(request, competition, who, event, item.heat.round, "Секретарь уже утвердил этот круг: изменить "
                                                                         "можно только через секретаря.", ok=False)
    return _saved(request, competition, who, event, item.heat.round, *_message(item.athlete.full_name, conflicts))


def _message(what: str, conflicts) -> tuple[str, bool]:
    if conflicts:
        names = ", ".join(i.athlete.full_name for i in conflicts[:5])
        return (f"Не сохранено у {names}: результат уже поменял кто-то другой (секретарь или Lynx). "
                "Проверьте и введите заново.", False)
    return f"Сохранено: {what}. Уже в онлайне.", True
