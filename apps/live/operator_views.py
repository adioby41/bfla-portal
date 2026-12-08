"""Операторы ввода: вход по PIN, список своих видов, ввод результатов с телефона или планшета.

Секретарь соревнования (вход на портал) попадает сюда без PIN и видит все виды."""

from __future__ import annotations

from django.core.cache import cache
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from apps.accounts.roles import can_manage
from apps.competitions.models import Competition
from apps.protocols.models import Heat, HeatEntry
from apps.protocols.services import results_apply

from .models import Operator
from .services import board, operator_input
from .services.pagecache import unchanged

PIN_TRIES = 10                 # неверных PIN с одного адреса
PIN_WINDOW = 15 * 60           # за 15 минут, потом пауза
# Неверных PIN на одно соревнование со всех адресов вместе: подбор с сотни адресов упирается сюда.
# Уже вошедшие операторы и секретарь работают дальше, ждут только новые входы по PIN.
PIN_TRIES_ALL = 40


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
    from apps.accounts.services.throttle import client_ip

    return client_ip(request)


def _count(key: str) -> int:
    """+1 к общему счётчику: окно начинается с первой ошибки и не продлевается следующими."""
    if cache.add(key, 1, PIN_WINDOW):
        return 1
    try:
        return cache.incr(key)
    except ValueError:                     # ключ успел истечь
        cache.set(key, 1, PIN_WINDOW)
        return 1


def _alert_pin_flood(competition) -> None:
    import logging

    logging.getLogger(__name__).warning("Подбор PIN операторов: соревнование %s", competition.pk)
    try:
        from apps.analytics import health

        health.send(f"⚠️ Подбор PIN операторов: «{competition.name}». {PIN_TRIES_ALL} неверных PIN за 15 минут "
                    f"с разных адресов, вход по PIN закрыт на 15 минут. Вошедшие операторы работают.")
    except Exception:  # noqa: BLE001 без Telegram просто запись в журнал
        pass


def login(request, pk):
    competition = get_object_or_404(Competition, pk=pk)
    if _who(request, competition):
        return redirect("live:op_home", pk=pk)
    error = ""
    if request.method == "POST":
        key = f"op-pin-fail:{pk}:{_client_ip(request)}"
        all_key = f"op-pin-fail-all:{pk}"
        fails = cache.get(key, 0)
        pin = "".join(ch for ch in request.POST.get("pin", "") if ch.isdecimal())
        if fails >= PIN_TRIES:
            error = "Слишком много неверных PIN. Подождите 15 минут или спросите PIN у секретаря."
        elif (cache.get(all_key) or 0) >= PIN_TRIES_ALL:
            error = ("Вход по PIN на это соревнование временно закрыт: слишком много неверных PIN. "
                     "Подождите 15 минут или войдите через секретаря.")
        else:
            operator = Operator.objects.filter(competition=competition, pin=pin).first() if len(pin) == 6 else None
            if operator is not None and operator.usable():
                cache.delete(key)
                request.session[_session_key(pk)] = [operator.pk, operator.pin]
                operator.last_seen_at = timezone.now()
                operator.save(update_fields=["last_seen_at"])
                return redirect("live:op_home", pk=pk)
            cache.set(key, fails + 1, PIN_WINDOW)
            if _count(all_key) == PIN_TRIES_ALL:
                _alert_pin_flood(competition)
            error = ("Этот PIN отключён или соревнование уже закончилось." if operator is not None
                     else "Неверный PIN.")
    return render(request, "live/op_login.html", {"competition": competition, "error": error})


def _chief(request, pk):
    """Главный оператор: вход по своему PIN. Секретарь ведёт PIN на своей странице."""
    competition = get_object_or_404(Competition, pk=pk)
    who = _who(request, competition)
    if who == "secretary":
        return competition, "secretary"
    if who is None or not who.chief:
        return competition, None
    return competition, who


def pins(request, pk):
    """Главный оператор выдаёт PIN операторам на сектора: создать, отключить, новый PIN, удалить."""
    from .manage_views import create_operator, operators_context

    competition, who = _chief(request, pk)
    if who == "secretary":
        return redirect("live:operators", pk=pk)
    if who is None:
        return redirect("live:op_login", pk=pk)
    if request.method == "POST":
        create_operator(request, competition, chief_allowed=False)
        return redirect("live:op_pins", pk=pk)
    return render(request, "live/operators.html", operators_context(request, competition, chief=who))


@require_POST
def pin_action(request, pk, op_id):
    from .manage_views import operator_change

    competition, who = _chief(request, pk)
    if who == "secretary":
        return redirect("live:operators", pk=pk)
    if who is None:
        return redirect("live:op_login", pk=pk)
    # главных операторов (и себя) меняет только секретарь
    operator = get_object_or_404(Operator, pk=op_id, competition=competition, chief=False)
    operator_change(request, operator)
    return redirect("live:op_pins", pk=pk)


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


def _context(competition, who, event, round_no: int | None, final_order: bool = False):
    heats = list(event.heats.prefetch_related("entries__athlete", "entries__entry_row").order_by("round", "number"))
    rounds = sorted({h.round for h in heats})
    if round_no not in rounds:
        round_no = rounds[-1] if rounds else None
    in_round = [h for h in heats if h.round == round_no]
    group = event.discipline.group
    for heat in in_round:
        # на одной дорожке бывает двое (600 м и длиннее): порядок по номеру строки, чтобы ввод не менял их местами
        heat.items = sorted(heat.entries.all(), key=lambda i: (i.position, i.pk))
        places = operator_input.heat_places(heat.items)
        for item in heat.items:
            item.heat_place = places.get(item.pk)
            item.time_text = operator_input.shown_time(item)
            item.team = item.entry_row.affiliation(competition)
        heat.wind_value = next((i.wind for i in heat.items if i.wind is not None), None)
    context = {"competition": competition, "who": who, "event": event, "heats": in_round, "round_no": round_no,
               "group": group, "is_track": group in operator_input.TRACK, "is_vertical": group == "jump_v",
               "is_horizontal": group in operator_input.HORIZONTAL,
               "wind": operator_input.wind_needed(event), "statuses": HeatEntry.Status.choices,
               "locked": round_no is not None and operator_input.round_locked(event, round_no)}
    names = {Heat.Round.HEATS: "Забеги / квалификация", Heat.Round.SEMI: "Полуфинал", Heat.Round.FINAL: "Финал"}
    context["rounds"] = [(r, names.get(r, str(r))) for r in rounds]
    items = [i for h in in_round for i in h.items]
    labels = dict(HeatEntry.Status.choices)
    for item in items:      # у каждого свой список статусов: с результатом только DQ
        item.status_choices = [(c, labels[c]) for c in operator_input.allowed_statuses(group, item)]
    if group in operator_input.HORIZONTAL:
        top = results_apply.top_eight(event, in_round)
        ready = bool(top and top.get("ready"))
        finalists = {i.pk for i in top["order"]} if ready else None
        for item in items:
            have = item.attempts if isinstance(item.attempts, list) else []
            item.slots = [(n, have[n - 1] if n <= len(have) and isinstance(have[n - 1], dict) else {})
                          for n in range(1, 7)]
            item.current = operator_input.current_attempt(item, finalists)
            item.current_slot = dict(item.slots).get(item.current, {}) if item.current else {}
            item.finalist = finalists is not None and item.pk in finalists
        context.update(final_ready=ready, final_order=final_order and ready)
        _queue(context, operator_input.sector_queue(event, items, in_round))
        if final_order and ready:
            # попытки 4-6: финалисты в порядке выступления (с 8-го места к 1-му), не вошедшие ниже
            by_pk = {i.pk: i for i in items}
            context["ordered"] = [by_pk[i.pk] for i in top["order"]]
            context["out"] = [by_pk[i.pk] for i in top["out"]]
        else:
            # со статусом (DNS, DNF, DQ, NM вручную) — в самый низ, порядок остальных как в секторе
            context["ordered"] = [i for i in items if not i.status] + [i for i in items if i.status]
            context["out"] = []
    if group == "jump_v":
        heights = operator_input.event_heights(event)
        now = operator_input.current_height(heights, items)
        for item in items:
            cells = item.attempts if isinstance(item.attempts, dict) else {}
            item.cells = [(h, cells.get(h, "")) for h in heights]
            item.done_cells = [(h, c) for h, c in item.cells if c]
            item.out = operator_input.out_of_competition(cells)
            item.now_cell = cells.get(now, "") if now else ""
            item.now_finished = operator_input.cell_finished(item.now_cell)
            # начальная высота: первая, где не пропуск; пока попыток нет, её можно поменять
            item.started = any(c.replace("-", "") for c in cells.values())
            item.start_height = next((h for h in heights if cells.get(h, "") != "-"), "")
        # выбывшие и со статусом опускаются вниз: оператору остаются те, кто ещё прыгает
        _queue(context, operator_input.sector_queue(event, items, in_round, now))
        active = [i for i in items if not (i.out or i.status)]
        tied = operator_input.jump_off_needed(items, active)
        for i in tied:
            i.jo_text = i.jump_off_text
        context.update(jump_off=tied, jump_off_next=operator_input.jump_off_next(event, tied, heights) if tied else "")
        context.update(heights=heights, now_height=now, cells=operator_input.VERTICAL_CELLS,
                       hj_buttons=operator_input.HJ_BUTTONS,
                       ordered=[i for i in items if not (i.out or i.status)],
                       out=[i for i in items if i.out or i.status])
    return context


QUEUE = [("now", "Сейчас"), ("ready", "Готовится"), ("next", "Следом")]


def _queue(context, queue) -> None:
    """Метки на карточках и строка сверху: 1 — выполняет попытку, 2 — готовится, 3 — следом."""
    context["queue"] = []
    for n, (item, (code, label)) in enumerate(zip(queue, QUEUE), start=1):
        item.queue_n, item.queue_code, item.queue_label = n, code, label
        context["queue"].append(item)


def _event_for(request, pk, event_id):
    competition = get_object_or_404(Competition, pk=pk)
    who = _who(request, competition)
    if who is None:
        return competition, None, None
    event = _events(who, competition).filter(pk=event_id).first()
    if event is None:
        raise Http404("Этот вид оператору не выдан")
    return competition, who, event


def _round(request):
    value = request.GET.get("round", "") or request.POST.get("round", "")
    return int(value) if value.isdecimal() else None


def _event_tag(request, pk, event_id, *args, **kwargs):
    from apps.lynx.views import _event_tag as tag

    return tag(request, pk, event_id)


@unchanged(_event_tag)
def event_page(request, pk, event_id):
    competition, who, event = _event_for(request, pk, event_id)
    if who is None:
        return redirect("live:op_login", pk=pk)
    context = _context(competition, who, event, _round(request), final_order=request.GET.get("final") == "1")
    if request.headers.get("HX-Request"):
        # обновление по сигналу: другой оператор или Lynx что-то ввёл
        return render(request, "live/_op_body.html", context)
    from apps.protocols.services import round_draft

    draft = round_draft.current(event) if _can_draft(who) else None
    context["final_draft"] = draft
    context["final_next"] = _can_draft(who) and draft is None and round_draft.target_round(event) is not None
    return render(request, "live/op_event.html", context)


def _card(request, competition, who, event, round_no, *, heat=None, item=None, message="", ok=True):
    """После сохранения отдаём только карточку (забег или спортсмена): поля в остальных карточках не трогаются."""
    context = _context(competition, who, event, round_no, final_order=request.POST.get("final") == "1")
    context.update({"card_message": message, "saved": ok and not message, "oob": True})
    if heat is not None:
        context["heat"] = next(h for h in context["heats"] if h.pk == heat.pk)
        return render(request, "live/_op_heat.html", context)
    if context["is_vertical"] or context["is_horizontal"]:
        # техника: обновляем весь вид — очередь «сейчас / готовится / следом», выбывшие вниз, текущая высота
        context.update({"message": context.pop("card_message"), "ok": ok and not message, "oob": False})
        return render(request, "live/_op_body.html", context)
    context["item"] = next(i for h in context["heats"] for i in h.items if i.pk == item.pk)
    return render(request, "live/_op_field_item.html", context)


LOCKED = "Секретарь уже утвердил этот круг: изменить можно только через секретаря."
EXPIRED = "Вход по PIN истёк, обновите страницу"


@require_POST
def save_heat(request, pk, event_id, heat_id):
    competition, who, event = _event_for(request, pk, event_id)
    if who is None:
        return HttpResponse(EXPIRED, status=403)
    heat = get_object_or_404(Heat.objects.prefetch_related("entries"), pk=heat_id, event=event)
    try:
        operator_input.save_heat(event, heat, request.POST)
    except operator_input.Locked:
        return _card(request, competition, who, event, heat.round, heat=heat, message=LOCKED, ok=False)
    except operator_input.InputError as exc:
        return _card(request, competition, who, event, heat.round, heat=heat, message=str(exc), ok=False)
    return _card(request, competition, who, event, heat.round, heat=heat)


@require_POST
def save_item(request, pk, event_id, item_id):
    competition, who, event = _event_for(request, pk, event_id)
    if who is None:
        return HttpResponse(EXPIRED, status=403)
    item = get_object_or_404(HeatEntry.objects.select_related("heat", "athlete"), pk=item_id, heat__event=event)
    posted = request.POST.copy()
    message = ""
    try:
        mark, height = request.POST.get("mark"), request.POST.get("height", "")
        jo_mark = request.POST.get("jo_mark")
        if request.POST.get("start_height") and event.discipline.group == "jump_v":
            cells = operator_input.start_height_cells(event, item, request.POST["start_height"])
            for h, cell in cells.items():
                posted[f"h-{item.pk}-{h}"] = cell
        elif jo_mark and event.discipline.group == "jump_v":
            posted[f"jo-{item.pk}"] = operator_input.next_jump_off(item.jump_off, request.POST.get("jo_height", ""),
                                                                   jo_mark)
        elif mark and event.discipline.group == "jump_v":
            # кнопка O, X, -, r или ⌫ у текущей высоты
            cells = item.attempts if isinstance(item.attempts, dict) else {}
            if height not in operator_input.event_heights(event):
                raise operator_input.InputError("Такой высоты нет: добавьте её плашкой сверху.")
            posted[f"h-{item.pk}-{height}"] = operator_input.next_cell(cells.get(height, ""), mark)
        operator_input.save_item(event, item, posted)
    except operator_input.Locked:
        message = LOCKED
    except operator_input.InputError as exc:
        message = str(exc)
    return _card(request, competition, who, event, item.heat.round, item=item, message=message, ok=not message)


@require_POST
def heights(request, pk, event_id):
    """Высота и шест: плашки высот — добавить новую или убрать лишнюю (если на ней ещё нет попыток)."""
    competition, who, event = _event_for(request, pk, event_id)
    if who is None:
        return HttpResponse(EXPIRED, status=403)
    message = ""
    try:
        if request.POST.get("remove"):
            operator_input.remove_height(event, request.POST["remove"])
        else:
            operator_input.add_height(event, request.POST.get("add", ""))
    except operator_input.InputError as exc:
        message = str(exc)
    else:
        from apps.lynx.services import push

        push.notify(competition.pk, {"t": "tables"}, event_id=event.pk)       # новые высоты сразу у зрителей и у других операторов
    context = _context(competition, who, event, _round(request))
    context.update({"message": message, "ok": not message})
    return render(request, "live/_op_body.html", context)


def _who_name(request, who) -> str:
    if who == "secretary":
        user = request.user
        return f"секретарь {user.get_full_name() or user.get_username()}"
    return f"оператор {who.name}"


def _can_draft(who) -> bool:
    """Черновик и публикацию следующего круга делают секретарь и главный оператор, остальным операторам кнопки нет."""
    return who == "secretary" or bool(getattr(who, "chief", False))


def final_draft(request, pk, event_id):
    """Черновик финала по правилам выхода: оператор сверяет с секретарём, правит дорожки, добавляет запасных
    из забегов и публикует. До публикации на сайте и в Lynx финала нет."""
    from django.contrib import messages

    from apps.protocols.services import round_draft

    competition, who, event = _event_for(request, pk, event_id)
    if who is None:
        return redirect("live:op_login", pk=pk)
    if not _can_draft(who):
        raise Http404("Финал формирует главный оператор или секретарь")
    url = redirect("live:op_final", pk=pk, event_id=event.pk)
    draft = round_draft.current(event)
    lanes = round_draft.lanes_of(event)
    if request.method == "POST":
        action = request.POST.get("action", "")
        name = _who_name(request, who)
        try:
            if action == "build":
                round_draft.create(event, name)
                messages.success(request, "Черновик сформирован по правилам выхода. На сайте его пока нет.")
                return url
            if draft is None:
                messages.error(request, "Черновика нет: сформируйте его по правилам.")
                return url
            if action == "delete":
                draft.delete()
                messages.success(request, "Черновик удалён.")
                return url
            previous = round_draft.previous_round(event, draft.round)
            draft.heats = round_draft.apply_form(draft.heats, request.POST, lanes=lanes, previous=previous)
            draft.updated_by = name
            draft.save(update_fields=["heats", "updated_by", "updated_at"])
            if action == "publish":
                count = round_draft.publish(event, draft, name)
                messages.success(request, f"Опубликовано: {count} участников. Финал виден на сайте, "
                                          "секретарю нужно заново скачать lynx.evt.")
                return redirect(f"{reverse('live:op_event', args=[pk, event.pk])}?round={draft.round}")
            messages.success(request, "Изменения сохранены в черновике.")
        except ValueError as exc:
            messages.error(request, str(exc))
        return url
    context = {"competition": competition, "who": who, "event": event, "draft": draft, "lanes": lanes,
               "target": round_draft.target_round(event)}
    if draft is not None:
        previous = round_draft.previous_round(event, draft.round)
        errors, notes = round_draft.check(draft.heats, lanes=lanes, previous=previous)
        heats = []
        for h in draft.heats:
            rows = []
            for r in h["lanes"]:
                info = previous.get(r["row"], {})
                item = info.get("item")
                rows.append({**r, "name": info.get("name", "?"), "bib": info.get("bib"), "result": info.get("result", ""),
                             "status": info.get("status", ""), "place": info.get("place"), "from_heat": info.get("heat"),
                             "team": item.entry_row.affiliation(competition) if item else "",
                             "notes": notes.get(r["row"], [])})
            heats.append({**h, "rows": rows, "clock": round_draft.start_clock(h),
                          "title": h.get("name") or ("Финал" if len(draft.heats) == 1 else f"Забег {h['number']}")})
        spare = round_draft.reserve(previous, draft.heats, event.discipline.lower_is_better)
        tied = set(draft.heats[0].get("tied", []) if draft.heats else [])
        for s in spare:
            s["team"] = s["item"].entry_row.affiliation(competition)
            s["tied"] = s["row"] in tied
        in_draft = {r["row"] for h in draft.heats for r in h["lanes"]}
        context["tied"] = [s for s in spare if s["tied"]] if not tied & in_draft else []
        context.update(heats=heats, errors=errors, spare=spare, round_name=dict(Heat.Round.choices)[draft.round])
    return render(request, "live/op_final.html", context)
