"""Секретарь соревнования без заявок: участники (Excel, вставка, вручную, номера видов Lynx) и операторы ввода."""

from __future__ import annotations

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from apps.accounts.roles import can_manage
from apps.competitions.models import Competition
from apps.entries.models import EntryRow
from apps.entries.services import open_start
from apps.protocols.models import HeatEntry

from .models import Operator

XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
MAX_UPLOAD = 5 * 1024 * 1024


def _competition(request, pk) -> Competition:
    competition = get_object_or_404(Competition, pk=pk)
    if not can_manage(request.user, competition):
        raise PermissionDenied("Участников и операторов ведёт секретарь соревнования")
    return competition


def _int(value) -> int | None:
    value = (value or "").strip()
    return int(value) if value.isdecimal() and len(value) <= 6 else None


@login_required
def participants(request, pk):
    competition = _competition(request, pk)
    if request.method == "POST":
        action = request.POST.get("action")
        if action == "import":
            _import(request, competition)
        elif action == "add":
            _add(request, competition)
        elif action == "lynx":
            _lynx_numbers(request, competition)
        elif action == "evt":
            _import_evt(request, competition)
        return redirect(reverse("live:participants", args=[pk]) + (f"#e{request.POST.get('event')}"
                                                                   if request.POST.get("event") else ""))
    events = list(competition.events.select_related("discipline", "age_group")
                  .order_by("start_at", "discipline__sort_order", "pk"))
    rows = (EntryRow.entered(competition).select_related("athlete", "event")
            .order_by("athlete__last_name", "athlete__first_name"))
    placed = {}
    for item in HeatEntry.objects.filter(heat__event__competition=competition).select_related("heat"):
        placed[item.entry_row_id] = item
    by_event: dict[int, list] = {}
    for row in rows:
        row.heat_entry = placed.get(row.pk)
        by_event.setdefault(row.event_id, []).append(row)
    for event in events:
        event.rows = sorted(by_event.get(event.pk, []), key=lambda r: (
            r.heat_entry is None, r.heat_entry.heat.round if r.heat_entry else 0,
            r.heat_entry.heat.number if r.heat_entry else 0, r.heat_entry.position if r.heat_entry else 0))
        event.unplaced = sum(1 for r in event.rows if r.heat_entry is None)
    return render(request, "live/participants.html", {
        "competition": competition, "events": events, "total": len({r.athlete_id for r in rows})})


def _import(request, competition):
    upload = request.FILES.get("file")
    try:
        if upload is not None:
            if upload.size > MAX_UPLOAD:
                raise open_start.ParticipantError("Файл больше 5 МБ: это не список участников.")
            table = open_start.read_table(content=upload.read())
        else:
            table = open_start.read_table(text=request.POST.get("text", ""))
    except open_start.ParticipantError as exc:
        messages.error(request, str(exc))
        return
    report = open_start.import_rows(competition, table)
    if report.added:
        messages.success(request, f"Добавлено строк: {report.added}. Из базы федерации: {report.from_db}, "
                                  f"без карточки: {report.guests}.")
    if report.problems:
        more = f" И ещё {len(report.problems) - 15}." if len(report.problems) > 15 else ""
        messages.warning(request, " ".join(report.problems[:15]) + more)


def _import_evt(request, competition):
    upload = request.FILES.get("evt")
    if upload is None:
        messages.error(request, "Выберите файл lynx.evt.")
        return
    if upload.size > MAX_UPLOAD:
        messages.error(request, "Файл больше 5 МБ: это не стартовый протокол Lynx.")
        return
    report = open_start.import_evt(competition, upload.read())
    if report.heats:
        text = f"Из Lynx загружено забегов и потоков: {report.heats}, участников: {report.added}."
        if report.numbered:
            text += " Номера Lynx записаны видам: " + "; ".join(report.numbered) + "."
        messages.success(request, text)
    if report.problems:
        more = f" И ещё {len(report.problems) - 15}." if len(report.problems) > 15 else ""
        messages.warning(request, " ".join(report.problems[:15]) + more)


def _add(request, competition):
    event = competition.events.filter(pk=_int(request.POST.get("event"))).select_related("discipline").first()
    last = request.POST.get("last", "").strip()
    first = request.POST.get("first", "").strip()
    if event is None or not last:
        messages.error(request, "Укажите вид и фамилию.")
        return
    year, birth = open_start._year(request.POST.get("year", ""))
    if open_start.is_relay(event):
        athlete, from_db = open_start.relay_team(" ".join(p for p in (last, first) if p), event), False
    else:
        athlete, from_db = open_start.get_athlete(last, first, event.sex if event.sex in ("M", "F") else "M",
                                                  year, birth, team=request.POST.get("team", ""))
    try:
        open_start.add_participant(event, athlete, team=request.POST.get("team", ""), bib=_int(request.POST.get("bib")),
                                   heat=_int(request.POST.get("heat")), lane=_int(request.POST.get("lane")))
    except open_start.ParticipantError as exc:
        messages.error(request, str(exc))
        return
    open_start.normalize_rounds(event)
    messages.success(request, f"{athlete.full_name} добавлен в «{event.short_label}»"
                              + (" (спортсмен из базы федерации)." if from_db else " (участник без карточки)."))


def _lynx_numbers(request, competition):
    changed, errors = 0, []
    wanted = {}
    for event in competition.events.all():
        raw = request.POST.get(f"lynx-{event.pk}")
        if raw is None:
            continue
        wanted[event.pk] = _int(raw)
    numbers = [n for n in wanted.values() if n]
    if len(numbers) != len(set(numbers)):
        messages.error(request, "Номера видов Lynx повторяются: у каждого вида свой номер.")
        return
    for event in competition.events.filter(pk__in=wanted):
        if event.lynx_number != wanted[event.pk]:
            event.lynx_number = wanted[event.pk]
            event.save(update_fields=["lynx_number"])
            changed += 1
    messages.success(request, f"Номера видов Lynx сохранены, изменено: {changed}.")


@login_required
@require_POST
def remove_row(request, pk, row_id):
    competition = _competition(request, pk)
    row = get_object_or_404(EntryRow.entered(competition).select_related("athlete"), pk=row_id)
    try:
        open_start.remove_participant(row)
    except open_start.ParticipantError as exc:
        messages.error(request, str(exc))
    else:
        messages.success(request, f"{row.athlete.full_name} убран из вида.")
    return redirect(reverse("live:participants", args=[pk]) + f"#e{row.event_id}")


@login_required
def template(request, pk):
    competition = _competition(request, pk)
    response = HttpResponse(open_start.template_xlsx(competition), content_type=XLSX)
    response["Content-Disposition"] = 'attachment; filename="uchastniki_shablon.xlsx"'
    return response


@login_required
def operators(request, pk):
    competition = _competition(request, pk)
    if request.method == "POST":
        create_operator(request, competition, chief_allowed=True)
        return redirect("live:operators", pk=pk)
    return render(request, "live/operators.html", operators_context(request, competition))


def create_operator(request, competition, *, chief_allowed: bool) -> None:
    """Новый PIN. Главного оператора назначает только секретарь; главному виды не нужны, ему открыты все."""
    name = request.POST.get("name", "").strip()[:100]
    if not name:
        messages.error(request, "Укажите, кто будет вводить: например, «Сектор длины».")
        return
    chief = chief_allowed and request.POST.get("chief") == "1"
    operator = Operator.objects.create(competition=competition, name=name, chief=chief,
                                       pin=Operator.new_pin(competition))
    if not chief:
        ids = [int(x) for x in request.POST.getlist("events") if x.isdecimal()]
        operator.events.set(competition.events.filter(pk__in=ids))
    messages.success(request, f"{'Главный оператор' if chief else 'Оператор'} «{name}» создан, PIN {operator.pin}.")


def operators_context(request, competition, chief=None) -> dict:
    """Страница PIN: у секретаря (chief=None) и у главного оператора (chief — он сам)."""
    events = list(competition.events.select_related("discipline", "age_group").order_by("start_at", "pk"))
    for e in events:
        e.kind = KINDS.get(e.discipline.group, "Другое")
        e.day = f"{timezone.localtime(e.start_at):%d.%m}" if e.start_at else ""

    def values(attr, key=None):
        return sorted({getattr(e, attr) for e in events if getattr(e, attr)}, key=key)

    filters = [
        ("disc", "Вид", sorted({e.discipline.name for e in events},
                               key=lambda n: min(e.discipline.sort_order for e in events if e.discipline.name == n))),
        ("kind", "Тип", [k for k in KIND_ORDER if any(e.kind == k for e in events)]),
        ("sex", "Пол", [x for x in ("М", "Ж") if any(e.sex_label == x for e in events)]),
        ("age", "Группа", sorted({e.age_group.get_category_display() for e in events})),
        ("day", "День", values("day")),
    ]
    by_chief = chief is not None
    return {
        "competition": competition, "by_chief": by_chief, "me": chief,
        "form_url": reverse("live:op_pins" if by_chief else "live:operators", args=[competition.pk]),
        "action_url": "live:op_pin_action" if by_chief else "live:operator_action",
        "operators": competition.operators.prefetch_related("events__discipline", "events__age_group"),
        "events": events, "filters": [f for f in filters if len(f[2]) > 1],
        "login_url": request.build_absolute_uri(reverse("live:op_login", args=[competition.pk]))}


KINDS = {"run": "Бег", "hurdles": "Бег", "steeple": "Бег", "walk": "Ходьба", "relay": "Эстафеты",
         "jump_h": "Прыжки", "jump_v": "Прыжки", "throw": "Метания", "combined": "Многоборье"}
KIND_ORDER = ["Бег", "Ходьба", "Эстафеты", "Прыжки", "Метания", "Многоборье", "Другое"]


@login_required
@require_POST
def operator_action(request, pk, op_id):
    competition = _competition(request, pk)
    operator_change(request, get_object_or_404(Operator, pk=op_id, competition=competition))
    return redirect("live:operators", pk=pk)


def operator_change(request, operator) -> None:
    """Отключить или включить PIN, выдать новый, удалить."""
    action = request.POST.get("action")
    if action == "toggle":
        operator.active = not operator.active
        operator.save(update_fields=["active"])
        messages.success(request, f"«{operator.name}»: PIN {'включён' if operator.active else 'отключён'}.")
    elif action == "new_pin":
        operator.pin = Operator.new_pin(operator.competition)
        operator.save(update_fields=["pin"])
        messages.success(request, f"«{operator.name}»: новый PIN {operator.pin}. Старый больше не работает.")
    elif action == "delete":
        operator.delete()
        messages.success(request, f"Оператор «{operator.name}» удалён.")
