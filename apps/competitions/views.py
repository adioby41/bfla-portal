from datetime import timedelta

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db.models import Count, Q
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.safestring import mark_safe

from apps.accounts.pagination import paginate
from apps.accounts.params import int_param, year_param
from apps.accounts.roles import can_manage, is_organizer, user_organization
from apps.entries.models import Entry, EntryRow
from apps.entries.services import checks
from apps.live.services.pagecache import guest_cache

from .models import Competition

MONTHS = ["январь", "февраль", "март", "апрель", "май", "июнь", "июль", "август", "сентябрь", "октябрь",
          "ноябрь", "декабрь"]


@guest_cache(window=30)
def home(request):
    qs = Competition.objects.filter(published=True, is_test=False).prefetch_related("age_groups")
    level = request.GET.get("level", "")
    season = request.GET.get("season", "")
    month = request.GET.get("month", "")
    city = request.GET.get("city", "").strip()
    if level:
        qs = qs.filter(level=level)
    if season:
        qs = qs.filter(season=season)
    if int_param(month, 1, 12):
        qs = qs.filter(start_date__month=int_param(month, 1, 12))
    if city:
        qs = qs.filter(city__icontains=city)

    today = timezone.localdate()
    tab = "past" if request.GET.get("tab") == "past" else "upcoming"
    year = request.GET.get("year", "")
    upcoming_qs = qs.filter(end_date__gte=today).order_by("start_date", "name")
    past_qs = qs.filter(end_date__lt=today).order_by("-start_date", "name")
    years = sorted({d.year for d in Competition.objects.filter(published=True, is_test=False, end_date__lt=today)
                    .values_list("start_date", flat=True)}, reverse=True)
    if year_param(year):
        past_qs = past_qs.filter(start_date__year=year_param(year))
    params = request.GET.copy()
    params.pop("page", None)
    page = paginate(request, past_qs, 20) if tab == "past" else None
    context = {
        "tab": tab,
        "n_upcoming": upcoming_qs.count(),
        "n_past": Competition.objects.filter(published=True, is_test=False, end_date__lt=today).count(),
        "competitions": list(upcoming_qs) if tab == "upcoming" else [],
        "page": page,
        "query": params.urlencode(),
        "years": years,
        "year": year,
        "levels": Competition.Level.choices,
        "seasons": Competition.Season.choices,
        "months": list(enumerate(MONTHS, start=1)),
        "filters": {"level": level, "season": season, "month": month, "city": city},
        "organization": user_organization(request.user),
    }
    return render(request, "competitions/home.html", context)


def entered_by_event(competition: Competition) -> list[dict]:
    """Заявленные по видам: вид, сколько человек и список с годом рождения, принадлежностью, PB и SB."""
    from django.db.models import Prefetch

    from apps.athletes.models import PersonalBest, SeasonBest

    # PB и SB только по видам соревнования и его сезону: все рекорды всех лет у сотен людей — секунда на вкладку
    disciplines = competition.events.values("discipline_id")
    rows = (
        EntryRow.entered(competition)
        .select_related("region", "region2", "athlete__region", "athlete__region2", "athlete__school",
                        "event__discipline", "event__age_group")
        .prefetch_related(
            Prefetch("athlete__personalbests", queryset=PersonalBest.objects.filter(discipline_id__in=disciplines)),
            Prefetch("athlete__seasonbests", queryset=SeasonBest.objects.filter(
                discipline_id__in=disciplines, season=competition.start_date.year)))
        .order_by("event__start_at", "event__discipline__sort_order", "event_id", "athlete__last_name")
    )
    groups: dict[int, dict] = {}
    seen: set[tuple[int, int]] = set()
    for row in rows:
        if (row.athlete_id, row.event_id) in seen:
            continue
        seen.add((row.athlete_id, row.event_id))
        a, d = row.athlete, row.event.discipline
        row.aff = row.affiliation(competition)
        row.sb = next((s for s in a.seasonbests.all()
                       if s.discipline_id == d.id and s.season == competition.start_date.year), None)
        row.pb = checks.athlete_pb(a, row.event, competition.start_date.year)
        group = groups.setdefault(row.event_id, {"event": row.event, "rows": []})
        group["rows"].append(row)
    return list(groups.values())


RESULTS_CACHE_SECONDS = 60
# Соревнование закончилось больше суток назад: результаты почти не меняются, а ключ всё равно сменится при любой правке.
# Сутки, а не минута: иначе первый зритель после минуты тишины ждёт полный пересчёт (1,4 с у Карбышева).
RESULTS_CACHE_SECONDS_DONE = 86400


def _results_html(competition, force: bool = False) -> str:
    """Вкладка «Результаты» (страница опрашивает её раз в 10 с). Готовый HTML лежит в кэше: зрители не пересчитывают
    протоколы на каждый запрос. Ключ меняется при любой правке результатов или утверждении вида, поэтому новые данные
    видны сразу; срок жизни нужен на случай массовых правок без updated_at (QuerySet.update).
    Пока один запрос пересчитывает новую версию, остальные получают предыдущую: сотня зрителей не считает её одновременно."""
    from django.core.cache import cache
    from django.db.models import Max

    from apps.protocols.models import HeatEntry

    events = competition.events.select_related("discipline", "age_group")
    official = events.filter(results_official_at__isnull=False)
    from django.db.models import Q

    stamp = official.aggregate(n=Count("pk"), last=Max("results_official_at"),       # и пересмотр (approval.py)
                               review=Count("pk", filter=Q(review_at__isnull=False)), review_last=Max("review_at"))
    from apps.protocols.models import PublishedProtocol

    items = HeatEntry.objects.filter(heat__event__competition=competition).aggregate(n=Count("pk"), last=Max("updated_at"))
    pdfs = PublishedProtocol.objects.filter(competition=competition).aggregate(n=Count("pk"), last=Max("created_at"))
    key = "results-tab:{}:{}:{}:{}:{}:{}:{}:{}:{}".format(
        competition.pk, stamp["n"], stamp["last"] and stamp["last"].timestamp(),
        stamp["review"], stamp["review_last"] and stamp["review_last"].timestamp(),
        items["n"], items["last"] and items["last"].timestamp(), pdfs["n"], pdfs["last"] and pdfs["last"].timestamp())
    html = None if force else cache.get(key)
    if html is not None:
        return html
    last_key, lock_key = f"results-tab:{competition.pk}:last", f"results-tab:{competition.pk}:lock"
    if not cache.add(lock_key, 1, 30) and not force:
        html = cache.get(last_key)
        if html is not None:
            return html
    try:
        html = _render_results(competition, official)
    finally:
        cache.delete(lock_key)
    done = competition.end_date and competition.end_date < timezone.localdate() - timedelta(days=1)
    ttl = RESULTS_CACHE_SECONDS_DONE if done else RESULTS_CACHE_SECONDS
    cache.set(key, html, ttl)
    cache.set(last_key, html, ttl)
    return html


def warm_results_tabs(days: int = 45) -> int:
    """Пересобрать вкладку «Результаты» недавних соревнований заранее (ночной пересчёт): иначе первый зритель после
    суток тишины ждёт полный пересчёт (~2 с у Карбышева, 14.12.2026)."""
    today = timezone.localdate()
    comps = Competition.objects.filter(published=True, start_date__lte=today,
                                       start_date__gte=today - timedelta(days=days))
    n = 0
    for competition in comps:
        _results_html(competition, force=True)
        n += 1
    return n


def _result_rows(competition, items) -> list:
    """Строки итоговой таблицы вида: только с результатом, по местам, с принадлежностью и пояснением статуса."""
    from apps.protocols.services.result_doc import order_key, place_text, status_note_text

    rows = sorted((i for i in items if i.result), key=order_key)
    for item in rows:
        item.place_label = place_text(item)                # число или «в/к» у выступавшего вне конкурса
        item.aff = item.entry_row.affiliation(competition)
        item.status_extra = status_note_text(item.status, item.status_note)
    return rows


def _render_results(competition, official) -> str:
    from django.template.loader import render_to_string

    from apps.scoring.services import standings as team_standings
    from apps.scoring.services import wa_top as wa_top_service

    from apps.protocols.services.published import ready_events

    from apps.protocols.views import public_start_days

    ready = ready_events(competition)
    # Стартовый список под результатами вида, как у WA (Дима 14.12.2026): вкладка «Стартовые» после утверждения
    # всех видов скрыта, а состав забегов остаётся виден здесь.
    starts: dict = {}
    if competition.start_published_at:
        for blocks in public_start_days(competition).values():
            for block in blocks:
                starts.setdefault(block["event"].pk, []).append(block)
    heats = team_standings.competition_heats(competition)     # все забеги соревнования за пару запросов
    overall = {}                                               # итог вида считается один раз: и для блоков, и для зачёта
    results_blocks = []
    from apps.live.services.photos import competition_photos

    photos = competition_photos(competition)                   # фотофиниш и кадры заступов из Lynx
    for event in official.order_by("start_at", "pk"):
        overall[event.pk] = team_standings.overall_items(event, heats.get(event.pk, []))
        rows = _result_rows(competition, overall[event.pk])
        if rows:
            results_blocks.append({"event": event, "rows": rows, "pdf_ready": event.pk in ready,
                                   "has_wind": any(i.wind is not None for i in rows),
                                   "start_blocks": starts.get(event.pk, []), "photos": photos.get(event.pk)})
    from apps.protocols.views import _team_matrix

    return render_to_string("competitions/_results.html", {
        "results_blocks": results_blocks,
        "matrix": _team_matrix(competition, overall),
        "wa_top": wa_top_service.top10(competition, official_only=True),
        "has_adults": any(g.category == "SEN" for g in competition.age_groups.all()),
    })


def _competition_version(request, pk, *args, **kwargs):
    from apps.lynx.services import push

    return str(push.version(pk))


@guest_cache(version=_competition_version, window=30)
def event_page(request, pk, event_id):
    """Страница вида как у WA (Дима 14.12.2026): плашка с временем, стартовый и итоговый протокол (открыть/скачать),
    результат и стартовый список по кругам. Сюда ведут ссылки «Старт» и «Результат» из «Программы»."""
    from apps.protocols.models import PublishedProtocol
    from apps.protocols.services.naming import event_titles
    from apps.protocols.views import public_start_days
    from apps.scoring.services import standings as team_standings

    competition = get_object_or_404(Competition, pk=pk, published=True)
    event = get_object_or_404(competition.events.select_related("discipline", "age_group"), pk=event_id)
    start_blocks = []
    if competition.start_published_at:
        for blocks in public_start_days(competition, event).values():
            start_blocks += blocks
    rows = []
    if event.results_official_at:
        rows = _result_rows(competition, team_standings.overall_items(event))
    pdf_ready = bool(event.results_official_at) and PublishedProtocol.objects.filter(
        event=event, kind="RS").exclude(file="").exists()
    from apps.live.services.photos import competition_photos

    b = {"event": event, "rows": rows, "pdf_ready": pdf_ready, "start_blocks": start_blocks,
         "has_wind": any(i.wind is not None for i in rows),
         "photos": competition_photos(competition, [event]).get(event.pk)}
    return render(request, "competitions/event.html", {
        "competition": competition, "event": event, "b": b, "title": event_titles(event)[0],
        "rounds": [sb for sb in start_blocks if sb["round_name"]],
    })


def no_start_events(competition):
    """Виды без опубликованного стартового и без результатов: их участники остаются на вкладке «Участники»."""
    events = competition.events.all()
    if competition.start_published_at:
        events = events.filter(heats__isnull=True, results_official_at__isnull=True)
    return events.values("pk")


def stage_tabs(competition) -> dict:
    """Какие вкладки соревнования показывать (Дима 14.12.2026), решение по видам:
    - «Участники», пока есть виды без стартовых (в ней только эти виды);
    - «Стартовые», пока есть вид с опубликованным стартом и без утверждённых результатов;
    - «Результаты» и «Командный зачёт», как только утверждён хоть один вид."""
    with_heats = competition.events.filter(heats__isnull=False)
    has_start = bool(competition.start_published_at) and with_heats.exists()
    return {
        # «Участники» остаются, пока есть заявленные в видах без стартовых (Дима 14.12.2026)
        "entered": not has_start or EntryRow.entered(competition).filter(
            event_id__in=no_start_events(competition)).exists(),
        "start": has_start and with_heats.filter(results_official_at__isnull=True).exists(),
        "results": competition.events.filter(results_official_at__isnull=False).exists(),
    }


@guest_cache(version=_competition_version, window=30)
def detail(request, pk):
    competition = get_object_or_404(Competition.objects.prefetch_related("age_groups"), pk=pk, published=True)
    tab = request.GET.get("tab", "info")
    events = competition.events.select_related("discipline", "age_group")

    show_entered = competition.entries_public or competition.status() != "open" or is_organizer(request.user)
    # Вкладки по этапам (Дима 14.12.2026), одинаково для всех соревнований. Старые ссылки ?tab= работают.
    tabs = stage_tabs(competition)
    entered_tab, start_tab, results_tab = tabs["entered"], tabs["start"], tabs["results"]
    entered = []
    if tab == "entered" and show_entered:
        entered = entered_by_event(competition)
        if competition.start_published_at:
            # виды со стартовыми уже на «Стартовых», здесь только виды без них
            left = set(no_start_events(competition).values_list("pk", flat=True))
            entered = [g for g in entered if g["event"].pk in left]

    organization = user_organization(request.user)
    my_entry = Entry.objects.filter(competition=competition, organization=organization).first() if organization else None
    teams = (
        competition.entries.exclude(status__in=[Entry.Status.DRAFT, Entry.Status.WITHDRAWN])
        # счёт по людям, как «Всего участников»: спортсмен с тремя видами один, эстафетные строки не считаются
        .annotate(n=Count("rows__athlete", distinct=True,
                          filter=~Q(rows__status__in=EntryRow.NOT_ENTERED)
                          & ~Q(rows__event__discipline__group="relay")))
        .select_related("organization")
    )
    def team_order(entry):
        org = entry.organization
        if org.kind == "foreign":
            group = 3  # иностранные после областей
        elif org.kind == "region_team":
            group = 1 if org.name == "г.Минск" else 0  # области по алфавиту, затем г.Минск
        else:
            group = 2
        return group, org.name.lower()

    teams = sorted(teams, key=team_order)
    days: dict = {}
    for event in events:
        key = timezone.localtime(event.start_at).date() if event.start_at else None
        days.setdefault(key, []).append(event)
    program_days: dict = {}
    program_events: dict | list = {}
    program_view = "disc" if request.GET.get("view") == "disc" else "day"
    if tab == "program":
        from apps.competitions.services import rounds as round_rows

        # Ссылки как у WA (Дима 14.12.2026): «Старт», когда старт опубликован и сформирован, «Результат» после
        # утверждения вида. Обе ведут на страницу вида.
        for event in events.prefetch_related("heats"):
            items = round_rows.rows(event) or [{"start": event.start_at, "label": ""}]
            page = reverse("competitions:event", args=[competition.pk, event.pk])
            # вид с результатом уходит из стартовых: только «Результаты»
            has_start = (bool(competition.start_published_at) and bool(event.heats.all())
                         and not event.results_official_at)
            for item in items:
                day = timezone.localtime(item["start"]).date() if item["start"] else None
                row = {"event": event, "start": item["start"], "label": item["label"], "day": day,
                       "start_url": f"{page}#start" if has_start else "",
                       "result_url": f"{page}#result" if event.results_official_at else ""}
                program_days.setdefault(day, []).append(row)
                program_events.setdefault(event.pk, {"event": event, "page": page, "rows": []})["rows"].append(row)
        program_days = {d: sorted(r, key=lambda x: (x["start"] is None, x["start"])) for d, r in
                        sorted(program_days.items(), key=lambda kv: (kv[0] is None, kv[0]))}
        program_events = sorted(program_events.values(), key=lambda g: (
            g["event"].sex != "M", g["event"].discipline.sort_order, g["event"].age_group_id or 0))
        for g in program_events:
            g["rows"].sort(key=lambda x: (x["start"] is None, x["start"]))

    team_table, team_matrix, team_groups = [], None, None
    if tab == "team" and competition.team_scoring and competition.masters:
        from apps.protocols.views import _team_matrix

        team_matrix = _team_matrix(competition)
    elif tab == "team" and competition.team_scoring:
        from apps.scoring.services import standings as team_standings

        totals, items = team_standings.standings(competition, official_only=True)
        team_table = [{"total": t, "rows": team_standings.scored_rows(t, items, competition)} for t in totals]
        team_groups = team_standings.team_groups(competition, totals)
        from apps.protocols.views import _team_matrix

        team_matrix = _team_matrix(competition)
    stats, meet_table = None, []
    if tab == "info":
        from apps.protocols.services import meet_records

        meet_table = meet_records.table(competition.meet_records)
        athletes = set(EntryRow.entered(competition).exclude(event__discipline__group="relay").order_by()
                       .values_list("athlete_id", "athlete__sex"))  # без order_by distinct считал бы строки заявок
        stats = {"total": len(athletes), "men": sum(1 for _, s in athletes if s == "M"),
                 "women": sum(1 for _, s in athletes if s == "F")}
    results_protocol = start_protocol = None
    if tab == "info":
        from apps.protocols.services import published

        results_protocol = published.collection_tile(competition)
        start_protocol = published.start_tile(competition)
    results_html = ""
    if tab == "results":
        results_html = mark_safe(_results_html(competition))  # HTML собран своим шаблоном с автоэкранированием
    start_days = {}
    if tab == "start" and competition.start_published_at:
        from apps.protocols.views import public_start_days

        # вид с утверждёнными результатами сразу уходит из стартовых (его старт виден на странице вида)
        for day, blocks in public_start_days(competition).items():
            blocks = [b for b in blocks if not b["event"].results_official_at]
            if blocks:
                start_days[day] = blocks
    context = {
        "start_days": start_days,
        "team_table": team_table,
        "team_groups": team_groups,
        "team_matrix": team_matrix,
        "stats": stats,
        "meet_table": meet_table,
        "results_html": results_html,
        "results_protocol": results_protocol,
        "start_protocol": start_protocol,
        "has_adults": any(g.category == "SEN" for g in competition.age_groups.all()),
        "competition": competition,
        "tab": tab,
        "days": days,
        "program_days": program_days,
        "program_events": program_events,
        "program_view": program_view,
        "entered": entered,
        "show_entered": show_entered,
        "entered_tab": entered_tab,
        "start_tab": start_tab,
        "results_tab": results_tab,
        "organization": organization,
        "my_entry": my_entry,
        "teams": teams,
        "is_organizer": can_manage(request.user, competition),
    }
    if tab == "results" and request.headers.get("HX-Request"):
        return HttpResponse(results_html)
    return render(request, "competitions/detail.html", context)


@login_required
def timetable(request, pk):
    """Техническое расписание: виды на графике по секторам, что идёт сейчас и что дальше. Только организаторам."""
    from apps.competitions.services import timetable as tt
    from apps.protocols.services.pdf import PdfUnavailable, render_pdf

    competition = get_object_or_404(Competition, pk=pk)
    if not can_manage(request.user, competition):
        raise PermissionDenied("Техническое расписание видят организаторы")
    if request.method == "POST":
        changed = tt.save_durations(competition, request.POST)
        messages.success(request, f"Длительность сохранена, видов изменено: {changed}." if changed
                         else "Длительность не менялась.")
        return redirect(reverse("competitions:timetable", args=[competition.pk]) + f"?day={request.POST.get('day', '')}")
    events = competition.events.select_related("discipline", "age_group").prefetch_related("heats__entries")
    if request.GET.get("pdf"):
        context = {"competition": competition, "table": tt.build(competition, events, fit_width=830)}
        try:
            content = render_pdf("competitions/timetable_pdf.html", context, base_url=request.build_absolute_uri("/"))
        except PdfUnavailable:
            return render(request, "competitions/timetable_pdf.html", context)
        response = HttpResponse(content, content_type="application/pdf")
        response["Content-Disposition"] = "inline; filename*=UTF-8''timetable.pdf"
        return response
    table = tt.build(competition, events)
    template = "competitions/_timetable.html" if request.headers.get("HX-Request") else "competitions/timetable.html"
    return render(request, template, {"competition": competition, "table": table,
                                      "open_day": request.GET.get("day", "")})



def callroom_pdf(request, pk):
    """PDF расписания call room: публике после публикации, организатору всегда (предпросмотр)."""
    from apps.competitions.services import callroom
    from apps.protocols.services.pdf import PdfUnavailable, render_pdf

    competition = get_object_or_404(Competition, pk=pk)
    organizer = is_organizer(request.user)
    if competition.callroom_published_at is None and not organizer:
        raise Http404("Расписание call room ещё не опубликовано")
    # Публике готовый PDF из кеша на 5 минут: WeasyPrint на каждое скачивание — секунды процессора.
    # Организатор видит предпросмотр всегда свежим.
    from django.core.cache import cache

    key = f"callroom-pdf:{competition.pk}:{competition.callroom_published_at and competition.callroom_published_at.timestamp()}"
    content = None if organizer else cache.get(key)
    if content is None:
        events = competition.events.select_related("discipline", "age_group").prefetch_related("heats")
        context = {"competition": competition, "days": callroom.by_day(competition, events), "pdf": True,
                   "draft": competition.callroom_published_at is None}
        template = "competitions/callroom_pdf.html"
        try:
            content = render_pdf(template, context, base_url=request.build_absolute_uri("/"))
        except PdfUnavailable:
            context["pdf"] = False
            return render(request, template, context)
        if not organizer:
            cache.set(key, content, 300)
    response = HttpResponse(content, content_type="application/pdf")
    response["Content-Disposition"] = "inline; filename*=UTF-8''callroom.pdf"
    return response
