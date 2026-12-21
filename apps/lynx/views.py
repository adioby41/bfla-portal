"""Приёмник Lynx: страница мониторинга портов, публичная страница «Онлайн», перенос онлайн-результатов в протокол."""

import re
from datetime import date, timedelta
from types import SimpleNamespace

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from apps.accounts.roles import can_manage, is_organizer
from apps.accounts.uploads import UploadError, check_image
from apps.competitions.models import Competition, CompetitionEvent
from apps.protocols.models import Heat, HeatEntry

from apps.live.services.pagecache import guest_cache, unchanged

from .models import LiveAttempt, LiveRun, LiveState
from .services import capture, ingest, ingest_test, marks, ports


@login_required
def monitor(request):
    if not is_organizer(request.user):
        raise PermissionDenied("Приёмник Lynx видит организатор и секретарь")
    status = capture.read_status(settings.LYNX_LOG_DIR, today=capture.local_now().strftime("%Y-%m-%d"))
    day = request.GET.get("day") or capture.local_now().strftime("%Y-%m-%d")
    rows = []
    for port, (label, _) in ports.PORTS.items():
        item = status.get(str(port), {})
        rows.append({"port": port, "label": label, "item": item})
    if request.headers.get("HX-Request"):
        return render(request, "lynx/_monitor_rows.html", {"rows": rows, "day": day})
    return render(request, "lynx/monitor.html", {"rows": rows, "day": day, "keys": _key_rows(request.user),
                                                 "test_key": ingest_test.current(), "feeds": _test_feeds()})


def _test_feeds():
    from .models import IngestTestFeed

    now = timezone.now()
    feeds = list(IngestTestFeed.objects.order_by("node", "ch", "nb"))
    for f in feeds:
        f.live = bool(f.last_seen and now - f.last_seen < timedelta(seconds=60))
        f.timer_fresh = bool(f.timer_at and now - f.timer_at < timedelta(seconds=5))
        f.parsed = ingest_test.parsed(f.ch, f.tail)
    return feeds


@login_required
def test_key(request):
    """Тестовый ключ Сборщика: выпустить новый, очистить данные теста; без POST — таблица для обновления."""
    if not is_organizer(request.user):
        raise PermissionDenied("Тестовый ключ видит организатор и секретарь")
    if request.method == "POST":
        from .models import IngestTestFeed

        if request.POST.get("action") == "clear":
            IngestTestFeed.objects.all().delete()
            messages.success(request, "Данные теста очищены.")
        else:
            ingest_test.issue()
            messages.success(request, "Выпущен новый тестовый ключ. Старый больше не принимается.")
        return redirect("lynx:monitor")
    return render(request, "lynx/_test_rows.html", {"feeds": _test_feeds()})


def _key_rows(user):
    """Соревнования для блока «Ключи для Сборщиков LIMIT»: идут сейчас или начнутся в ближайшие 60 дней."""
    from apps.accounts.roles import managed_competitions

    today = timezone.localdate()
    query = Competition.objects.filter(end_date__gte=today - timedelta(days=1), start_date__lte=today + timedelta(days=60))
    return list(managed_competitions(user, query).order_by("start_date", "name")[:50])


SECTOR_FRESH = timedelta(minutes=5)       # 5 минут без вызова и таймера: с сектора убираем
RESULT_SHOW = timedelta(seconds=5)        # результат попытки висит 5 секунд, потом уже следующий спортсмен


def _attempt_text(last, vertical: bool) -> str:
    if last is None:
        return ""
    if vertical:
        return f"{last.height:.2f} {last.cell}" if last.cell else ""
    if last.mark is not None:
        wind = f" ({last.wind:+.1f})" if last.wind is not None else ""
        return f"{last.mark:.2f}{wind}"
    return last.kind or ""


def _sector_result(state, event) -> str:
    """Результат попытки вызванного спортсмена, если она уже пришла из FieldLynx после вызова: «12.15», «X», «1.85 XO»."""
    query = LiveAttempt.objects.filter(competition_id=state.competition_id, event_no=state.event_no, bib=state.bib)
    if state.called_at:
        query = query.filter(updated_at__gte=state.called_at)
    vertical = event.discipline.group == "jump_v"
    if state.attempt and not vertical:
        query = query.filter(attempt=state.attempt)
    return _attempt_text(query.order_by("-updated_at").first(), vertical)


def _now_blocks(competition):
    """Что на каждом секторе сейчас: спортсмен и таймер. Таймер старше 5 секунд не показываем.

    Показываем только настоящее: технический вид из программы, спортсмен из его стартового списка, вызов свежий
    (не старше 5 минут), результаты вида ещё не утверждены. Тестовые данные FieldLynx и вчерашний вызов не висят."""
    now = timezone.now()
    blocks = []
    manual = _manual_field_events(competition, None)
    for state in LiveState.objects.filter(competition=competition).order_by("notebook"):
        if not state.bib or not state.called_at and not state.name:
            continue
        stamp = max((t for t in (state.called_at, state.timer_at) if t), default=None)
        if stamp is None or now - stamp > SECTOR_FRESH:
            continue
        event = (competition.events.filter(lynx_number=state.event_no, discipline__group__in=FIELD_GROUPS)
                 .select_related("discipline", "age_group").first())
        if event is None or event.results_official_at or event in manual:
            continue                       # вид с вводом результатов: сектор по вводу, не по FieldLynx
        start = ingest.start_order(competition, state.event_no)
        order = [b for b, _, _ in start]
        if state.bib not in order:
            continue
        from apps.live.services.board import field_complete

        made = ingest._live_filter(competition, state.event_no).values_list("bib", "attempt", "mark", "cell", "height")
        complete = field_complete(event.discipline.group, list(made))
        last = ingest._live_filter(competition, state.event_no).order_by("-updated_at").first()
        if last and now - last.updated_at < RESULT_SHOW and (last.bib != state.bib or complete):
            # попытка только что записана: 5 секунд показываем её результат, следующего вызванного потом
            names = {b: n for b, n, _ in start}
            shown = SimpleNamespace(name=names.get(last.bib) or last.name, bib=last.bib, notebook=state.notebook,
                                    attempt=None if last.height else last.attempt, event_no=state.event_no)
            nxt = None if complete else state.bib
            left = RESULT_SHOW - (now - last.updated_at)
            blocks.append({"state": shown, "event": event, "next_bib": nxt, "next_name": names.get(nxt, ""),
                           "seconds": None, "timer": None, "hold_in": max(1, int(left.total_seconds()) + 1),
                           "result": _attempt_text(last, event.discipline.group == "jump_v") or "—"})
            continue
        if complete and not (state.timer_at and now - state.timer_at < ingest.TIMER_STALE):
            continue                       # все попытки сделаны: сектор закончил
        fresh = state.timer_at and now - state.timer_at < ingest.TIMER_STALE
        seconds = state.timer_seconds if fresh else None
        result = _sector_result(state, event)
        if result:
            seconds = None                 # попытка записана: таймер выключаем, показываем результат
        skip = ingest.absent_bibs(order, {m[0] for m in made}, state.bib)
        nxt = ingest.next_bib(order, state.bib, skip=skip)
        next_name = next((n for b, n, _ in start if b == nxt), "")
        blocks.append({"state": state, "event": event, "next_bib": nxt, "next_name": next_name,
                       "seconds": seconds, "result": result,
                       "timer": None if seconds is None else f"{seconds // 60}:{seconds % 60:02d}"})
    return blocks + _manual_now_blocks(competition)


FIELD_GROUPS = ("jump_h", "jump_v", "throw")


def _manual_field_events(competition, now) -> list:
    """Технические виды с вводом результатов (соревнование без заявок); с now только где последний ввод не старше
    2 минут (вид идёт), без now все, где ввод был: для них вызов FieldLynx не показываем."""
    from apps.live.services.board import FIELD_WINDOW

    if not competition.is_open_mode:
        return []
    query = HeatEntry.objects.filter(heat__event__competition=competition, heat__event__discipline__group__in=FIELD_GROUPS,
                                     heat__event__results_official_at__isnull=True).exclude(attempts=[]).exclude(attempts={})
    if now is not None:
        query = query.filter(updated_at__gte=now - FIELD_WINDOW)
    from django.db.models import Max

    stamps = dict(query.values_list("heat__event_id").annotate(last=Max("updated_at")))
    events = competition.events.filter(pk__in=list(stamps)).select_related("discipline", "age_group", "competition")
    numbers = [e.lynx_number for e in events if e.lynx_number is not None]
    lynx = dict(LiveAttempt.objects.filter(competition=competition, event_no__in=numbers).values_list("event_no")
                .annotate(last=Max("updated_at")))
    # FieldLynx прислал попытку позже ввода: вид снова по FieldLynx
    return [e for e in events if e.lynx_number not in lynx or stamps[e.pk] >= lynx[e.lynx_number]]


def _manual_now_blocks(competition) -> list[dict]:
    """«Сейчас на секторе» по вводу результатов: кто в секторе и кто следом, как у оператора."""
    from apps.live.services import board

    blocks = []
    for event in _manual_field_events(competition, timezone.now()):
        view = board.event_view(event, brief=True)
        live = next((r for r in view["rounds"] if r["status"] == "live"), None)
        if live is None:
            continue
        for b in live["blocks"]:
            rows = b["rows"]
            cur = next((r for r in rows if r.get("state") == "now"), None)
            if cur is None:
                continue
            nxt = next((r for r in rows if r.get("state") == "next"), None)
            if event.discipline.group == "jump_v":
                bar = b.get("bar_now") or ""
                attempt, result = None, (f"{bar} {cur['cells'].get(bar, '')}".strip() if bar else "")
            else:
                made = sum(1 for a in cur["attempts"] if a.get("missing") or (a.get("m") or "").strip())
                attempt, result = (made + 1 if made < 6 else None), ""
            state = SimpleNamespace(name=cur["name"], bib=cur["bib"], attempt=attempt, notebook="",
                                    event_no=event.lynx_number)
            blocks.append({"state": state, "event": event, "next_bib": nxt["bib"] if nxt else None,
                           "next_name": nxt["name"] if nxt else "", "seconds": None, "timer": None,
                           "result": result})
    return blocks


def _lynx_numbers(competition, field: bool) -> set[int]:
    """Номера Lynx видов программы нужного рода: попытки FieldLynx подходят только технике, забеги FinishLynx только бегу.
    Попытки с номером беговых видов (тестовые данные FieldLynx, другой файл видов) сюда не попадают."""
    events = competition.events.filter(lynx_number__isnull=False)
    events = events.filter(discipline__group__in=FIELD_GROUPS) if field else events.exclude(discipline__group__in=FIELD_GROUPS)
    return set(events.values_list("lynx_number", flat=True))


def _event_blocks(competition, only_unmatched=False):
    """Попытки FieldLynx по видам. only_unmatched: только те, что не подошли ни к одному техническому виду программы."""
    out = []
    current = {s.event_no: s.bib for s in LiveState.objects.filter(competition=competition) if s.bib}
    numbers = LiveAttempt.objects.filter(competition=competition).order_by("event_no").values_list(
        "event_no", flat=True).distinct()
    known = _lynx_numbers(competition, field=True) if only_unmatched else set()
    for number in numbers:
        if number in known:
            continue
        event = competition.events.filter(lynx_number=number, discipline__group__in=FIELD_GROUPS).select_related(
            "discipline", "age_group").first()
        rows = ingest.event_live_rows(competition, number, current.get(number))
        vertical = bool(event and event.discipline.group == "jump_v")
        heights = sorted({h for r in rows for h in r["cells"]}) if vertical else []
        out.append({"number": number, "event": event, "rows": rows, "vertical": vertical, "heights": heights,
                    "cols": range(1, max([len(r["attempt_list"]) for r in rows] + [3]) + 1),
                    "pending": sum(r["pending"] for r in rows)})
    return out


def _run_blocks(competition, only_unmatched=False):
    bibs = marks.bib_athletes(competition)
    runs = LiveRun.objects.filter(competition=competition).select_related(
        "competition", "event__discipline", "event__age_group", "event__competition").order_by("event_no", "round", "heat")
    if only_unmatched:
        runs = runs.exclude(event_no__in=_lynx_numbers(competition, field=False))
    return [ingest.run_display(r, bibs) for r in runs]


def _online_version(request, pk, *args, **kwargs):
    from .services import push

    return str(push.version(pk))


def _event_tag(request, pk, event_id, *args, **kwargs):
    from .services import push

    event = (CompetitionEvent.objects.filter(pk=event_id, competition_id=pk)
             .select_related("discipline", "competition").first())
    tag = push.event_tag(pk, event_id, event.lynx_number if event else None)
    if event is not None and event.combined_lynx_from:
        from apps.protocols.services import combined_parts

        # многоборье: данные идут по номерам видов 9401, 9402, …
        first = event.combined_lynx_from
        tag += "|" + "|".join(push.event_tag(pk, event_id, n).rsplit(".", 1)[-1]
                              for n in range(first, first + len(combined_parts.program(event))))
    return tag


@unchanged(_online_version)
@guest_cache(version=_online_version)
def online(request, pk):
    """Публичная страница «Онлайн»: что идёт сейчас, последние результаты и расписание со статусом каждого круга.
    Подробности вида на отдельной странице. Данные Lynx неофициальные до утверждения секретарём."""
    from apps.live.services import board

    competition = get_object_or_404(Competition, pk=pk, published=True)
    days = board.schedule(competition)
    today = timezone.localdate()
    is_secretary = can_manage(request.user, competition)
    # Публика видит только виды из программы. Данные Lynx с чужим номером вида (тестовый или не тот забег,
    # открытый в FinishLynx) показываются одному секретарю, чтобы он заметил ошибку.
    context = {"competition": competition, "now_blocks": _now_blocks(competition), "days": days,
               "day": board.pick_day(days, today), "running": board.now_running(days), "latest": board.latest(days),
               "events": _event_blocks(competition, only_unmatched=True) if is_secretary else [],
               "runs": _run_blocks(competition, only_unmatched=True) if is_secretary else [],
               "is_secretary": is_secretary}
    # «Сейчас идёт» одной лентой плашек: забег на дорожке или вид на секторе с вызванным спортсменом
    sectors = {b["event"].pk: b for b in context["now_blocks"]}
    cards = [{**item, "sector": sectors.pop(item["event"].pk, None)} for item in context["running"]]
    cards += [{"event": b["event"], "round": None, "label": "", "start": None, "on_air": None, "sector": b}
              for b in sectors.values()]
    context["cards"] = cards
    if request.headers.get("HX-Request") and request.GET.get("part") == "schedule":
        return render(request, "lynx/_online_schedule.html", context)
    if request.headers.get("HX-Request"):
        return render(request, "lynx/_online_board.html", context)
    return render(request, "lynx/online.html", context)


@unchanged(_event_tag)
@guest_cache(version=_online_version)
def online_event(request, pk, event_id):
    """Онлайн одного вида: круги, забеги или потоки; стартовый список, неофициальные данные Lynx, утверждённые результаты."""
    from apps.live.services import board

    competition = get_object_or_404(Competition, pk=pk, published=True)
    event = get_object_or_404(competition.events.select_related("discipline", "age_group", "competition"), pk=event_id)
    view = board.event_view(event)
    rounds = view["rounds"]
    asked = request.GET.get("round")
    chosen = next((r for r in rounds if str(r["round"]) == asked), None)
    if chosen is None and rounds:          # по умолчанию круг, который идёт, иначе последний с данными, иначе первый
        chosen = (next((r for r in rounds if r["status"] == "live"), None)
                  or next((r for r in reversed(rounds) if r["status"] in ("official", "unofficial")), None)
                  or rounds[0])
    pending = 0
    if event.lynx_number is not None and view["is_field"]:
        pending = ingest._live_filter(competition, event.lynx_number).filter(approved_at__isnull=True).count()
    if event.discipline.group == "combined":
        from apps.protocols.services import combined_parts

        view["combined"] = combined_parts.live_standings(event)
    from apps.protocols.services.naming import event_titles

    context = {**view, "competition": competition, "chosen": chosen, "is_secretary": can_manage(request.user, competition),
               "pending": pending, "event_title": event_titles(event)[0], "now_blocks": [b for b in _now_blocks(competition)
                                                   if b["event"] is not None and b["event"].pk == event.pk]}
    if request.headers.get("HX-Request"):
        # строка «Сейчас» в шапке вида обновляется вместе с телом страницы (htmx hx-swap-oob)
        return render(request, "lynx/_online_event_body.html", {**context, "oob_now": True})
    return render(request, "lynx/online_event.html", context)


@login_required
@require_POST
def approve(request, event_id):
    """Секретарь принимает онлайн-результаты вида в протокол."""
    event = get_object_or_404(CompetitionEvent.objects.select_related("competition", "discipline"), pk=event_id)
    if not can_manage(request.user, event):
        raise PermissionDenied("Принять результаты может секретарь или организатор")
    from apps.protocols.services import approval

    if approval.locked(event):
        messages.error(request, "Вид утверждён: результаты из Lynx не принимаются. Для правки нажмите «Пересмотр».")
    elif event.lynx_number is None:
        messages.error(request, "У вида нет номера Lynx: сначала сформируйте старт.")
    else:
        result = ingest.approve_event(event)
        text = f"Принято из Lynx: спортсменов {result['athletes']}, попыток {result['attempts']}."
        if result["unmatched"]:
            text += " Нет в протоколе вида: № " + ", ".join(str(b) for b in result["unmatched"]) + "."
        (messages.warning if result["unmatched"] else messages.success)(request, text)
    return redirect("protocols:results", event_id=event.pk)


@login_required
@require_POST
def approve_run(request, run_id):
    """Секретарь принимает забег FinishLynx в протокол. «ОФИЦИАЛЬНЫЕ» из Lynx этого не заменяют."""
    run = get_object_or_404(LiveRun.objects.select_related("competition"), pk=run_id)
    if not can_manage(request.user, run):
        raise PermissionDenied("Принять результаты может секретарь или организатор")
    from apps.protocols.models import Heat
    from apps.protocols.services import approval

    heat = (Heat.objects.filter(event__competition=run.competition, event__lynx_number=run.event_no, round=run.round,
                                number=run.heat).select_related("event").first())
    if heat is not None and approval.locked(heat.event, heat.round):
        messages.error(request, "Вид утверждён: забег из Lynx не принят. Для правки нажмите «Пересмотр».")
        result = None
    else:
        result = ingest.approve_run(run)
    if result is None:
        pass
    elif result["no_heat"]:
        messages.error(request, "В протоколе нет такого забега: сформируйте старт вида.")
    else:
        text = f"Принят забег из Lynx: спортсменов {result['applied']}."
        if result["unmatched"]:
            text += " Нет в протоколе: № " + ", ".join(str(b) for b in result["unmatched"]) + "."
        (messages.warning if result["unmatched"] else messages.success)(request, text)
    if run.event_id:
        return redirect("lynx:online_event", pk=run.competition_id, event_id=run.event_id)
    return redirect("lynx:online", pk=run.competition_id)


@login_required
@require_POST
def upload_heat_photo(request, heat_id):
    """Секретарь загружает фотофиниш на один забег вручную (когда из Lynx снимка нет)."""
    heat = get_object_or_404(Heat.objects.select_related("event__competition"), pk=heat_id)
    competition = heat.event.competition
    if not can_manage(request.user, competition):
        raise PermissionDenied("Загрузить снимок может секретарь или организатор")
    f = request.FILES.get("photo")
    if f is None:
        messages.warning(request, "Выберите файл снимка.")
    else:
        try:
            check_image(f)
        except UploadError as exc:
            messages.warning(request, f"{f.name}: {exc}")
        else:
            heat.photo.save(f"heat{heat.pk}-{f.name}", f, save=True)
            if heat.event.lynx_number:
                from .services import push

                push.notify(competition.pk, {"t": "tables"}, event_no=heat.event.lynx_number)
            messages.success(request, f"Фотофиниш загружен: {heat.label}.")
    return redirect("lynx:online_event", pk=competition.pk, event_id=heat.event_id)


PHOTO_NAME = re.compile(r"^(\d+)-(\d+)-(\d+)\.(jpe?g|png)$", re.IGNORECASE)


@login_required
@require_POST
def upload_photos(request, pk):
    """Секретарь загружает снимки фотофиниша: имя файла как у FinishLynx «001-1-01.jpg» (вид, круг, забег)."""
    competition = get_object_or_404(Competition, pk=pk)
    if not can_manage(request.user, competition):
        raise PermissionDenied("Загрузить снимки может секретарь или организатор")
    done, errors = 0, []
    for f in request.FILES.getlist("photos"):
        m = PHOTO_NAME.match(f.name)
        if not m:
            errors.append(f"{f.name}: имя должно быть вида 001-1-01.jpg")
            continue
        run = LiveRun.objects.filter(competition=competition, event_no=int(m.group(1)), round=int(m.group(2)),
                                     heat=int(m.group(3))).first()
        if run is None:
            errors.append(f"{f.name}: забег ещё не пришёл из Lynx")
            continue
        try:
            check_image(f)
        except UploadError as exc:
            errors.append(f"{f.name}: {exc}")
            continue
        run.photo.save(f.name, f, save=True)
        done += 1
    if done:
        messages.success(request, f"Снимков загружено: {done}.")
    if errors:
        messages.warning(request, "; ".join(errors[:5]))
    return redirect("lynx:online", pk=competition.pk)


FOUL_NAME = re.compile(r"^z(\d+)-(\d+)-(\d+)\.(jpe?g|png)$", re.IGNORECASE)


@login_required
@require_POST
def upload_fouls(request, pk):
    """Фото заступов: имя файла «z15-121-2.jpg» (вид Lynx, нагрудный номер, попытка). Снимок виден у попытки."""
    competition = get_object_or_404(Competition, pk=pk)
    if not can_manage(request.user, competition):
        raise PermissionDenied("Загрузить снимки может секретарь или организатор")
    done, errors = 0, []
    for f in request.FILES.getlist("fouls"):
        m = FOUL_NAME.match(f.name)
        if not m:
            errors.append(f"{f.name}: имя должно быть вида z15-121-2.jpg")
            continue
        attempt = LiveAttempt.objects.filter(competition=competition, event_no=int(m.group(1)), bib=int(m.group(2)),
                                             attempt=int(m.group(3))).order_by("-round").first()
        if attempt is None:
            errors.append(f"{f.name}: такой попытки нет")
            continue
        try:
            check_image(f)
        except UploadError as exc:
            errors.append(f"{f.name}: {exc}")
            continue
        attempt.photo.save(f.name, f, save=True)
        done += 1
    if done:
        messages.success(request, f"Снимков заступов загружено: {done}.")
    if errors:
        messages.warning(request, "; ".join(errors[:5]))
    return redirect("lynx:online", pk=competition.pk)
