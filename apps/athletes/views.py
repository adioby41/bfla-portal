"""Публичные страницы: реестр спортсменов, карточка спортсмена, страница тренера. Без персональных данных."""

from urllib.parse import urlencode

from django.db.models import Q
from django.http import Http404
from django.utils import timezone
from django.shortcuts import get_object_or_404, render

from apps.accounts.models import Region
from apps.accounts.pagination import paginate
from apps.accounts.params import int_param, year_param
from apps.entries.models import EntryRow
from apps.entries.services.validation import category_birth_years
from apps.live.services.pagecache import guest_cache

from .models import Athlete, AthleteSchool, Coach, ProtocolResult, SportsSchool
from .services.visibility import has_results_q, public, sees_all


AGE_FILTERS = {"U14": "U14", "U16": "U16", "U18": "U18", "U20": "U20", "U23": "U23", "SEN": "Взрослые"}


def registry(request):
    # В реестре только спортсмены Беларуси: иностранцы остаются в базе для заявок, но не показываются
    # регион «Беларусь» (сборники WA без области: Зверева, Девятовский) — свои, их показываем
    qs = (Athlete.objects.exclude(status=Athlete.Status.ARCHIVED)
          .exclude(Q(region__kind=Region.Kind.COUNTRY) & ~Q(region__name="Беларусь"))
          .select_related("region", "region2", "school"))
    qs = public(qs, request.user, whole_base=True)       # карточки без результатов скрыты до первого результата
    q = request.GET.get("q", "").strip()
    sex = request.GET.get("sex", "")
    region = request.GET.get("region", "")
    year_from, year_to = request.GET.get("from", ""), request.GET.get("to", "")
    age = request.GET.get("age", "")
    if q:
        for word in q.split():
            qs = qs.filter(Q(last_name__icontains=word) | Q(first_name__icontains=word)
                           | Q(last_name__icontains=word.capitalize()) | Q(first_name__icontains=word.capitalize())
                           | Q(last_name_lat__icontains=word) | Q(former_names__icontains=word)
                           | Q(former_names__icontains=word.capitalize()))
    if sex in ("M", "F"):
        qs = qs.filter(sex=sex)
    region_id = int_param(region)
    if region_id:
        qs = qs.filter(Q(region_id=region_id) | Q(region2_id=region_id))
    # год вне 1–9999 и «²» вместо цифры фильтром не считаем: раньше страница на них падала
    if year_param(year_from):
        qs = qs.filter(birth_date__year__gte=year_param(year_from))
    if year_param(year_to):
        qs = qs.filter(birth_date__year__lte=year_param(year_to))
    if age in AGE_FILTERS:
        # группа в текущем году (меняется 1 января), как метка у спортсмена
        oldest, youngest = category_birth_years(age, timezone.localdate().year)
        if oldest:
            qs = qs.filter(birth_date__year__gte=oldest)
        if youngest:
            qs = qs.filter(birth_date__year__lte=youngest)
    # действующий — есть результат за последние 2 года (зелёный кружок)
    from datetime import timedelta

    from django.db.models import Exists, OuterRef

    # «закончил выступать» проверяем у самого спортсмена, а не внутри подзапроса: иначе Postgres собирает
    # всех действующих спортсменов базы (около 100 тысяч строк) на каждую страницу реестра
    recent = ProtocolResult.objects.filter(athlete=OuterRef("pk"), date__gte=timezone.localdate() - timedelta(days=730))
    qs = qs.annotate(current=_current(recent))
    active = request.GET.get("active", "")
    if active == "1":
        qs = qs.filter(current=True)
    elif active == "0":
        qs = qs.filter(current=False)
    page = paginate(request, qs, 50)
    params = request.GET.copy()
    params.pop("page", None)
    act = params.copy()
    act.pop("active", None)
    active_links = []
    for code, label in [("", "Все"), ("1", "Действующие"), ("0", "Не выступают 2 года")]:
        link = act.copy()
        if code:
            link["active"] = code
        active_links.append((code, label, "?" + link.urlencode() if link else "?"))
    # Плашки групп, как в рекордах: остальные фильтры сохраняются, повторный клик снимает группу
    base = params.copy()
    base.pop("age", None)
    age_links = []
    for code, label in [("", "Все"), *AGE_FILTERS.items()]:
        link = base.copy()
        if code:
            link["age"] = code
        age_links.append((code, label, "?" + link.urlencode() if link else "?"))
    return render(request, "athletes/registry.html", {
        "age_links": age_links, "active_links": active_links, "active": active,
        "page": page, "q": q, "sex": sex, "region": region, "year_from": year_from, "age": age,
        "age_filters": AGE_FILTERS,
        "year_to": year_to, "regions": Region.objects.exclude(kind=Region.Kind.COUNTRY),
        "query": params.urlencode(),
    })


def _wind(w) -> str:
    return "" if w is None else f"{w:+.1f}"


def _sb_chart(athlete, sbs, results=()) -> list[dict]:
    """СБ по годам для основных видов: стадион и зал (шорт-трек) отдельными линиями. Только электронное время.
    В точке для подсказки: дата, соревнование, ветер и место (место берётся из результата протокола)."""
    places = {(r.discipline_id, r.date, r.result): r.place for r in results if r.place}
    mains = list(athlete.main_disciplines.all())
    if not mains:
        return []
    out = []
    for main in mains:
        base = main.code.removesuffix("-sh")
        lines = []
        for code, label in ((base, "стадион"), (base + "-sh", "манеж")):
            points = sorted((s for s in sbs if s.discipline.code == code and s.value is not None
                             and not s.hand_timed and not s.implement), key=lambda s: s.season)
            if points:
                lines.append({"label": label, "points": [
                    {"x": s.season, "y": float(s.value), "r": s.result, "d": s.date.isoformat() if s.date else "",
                     "c": s.competition[:90], "w": _wind(s.wind), "p": places.get((s.discipline_id, s.date, s.result))}
                    for s in points]})
        if lines and sum(len(l["points"]) for l in lines) >= 2:
            out.append({"name": main.name, "lower": main.lower_is_better, "unit": main.unit, "lines": lines})
    return out


def _analytics(results) -> dict:
    """Данные вкладки «Аналитика»: результаты по видам (для «результатов по уровням») и старты/победы по сезонам."""
    by_disc, seasons = {}, {}
    for r in results:
        y = seasons.setdefault(r.date.year, {"year": r.date.year, "starts": set(), "wins": 0, "podiums": 0})
        y["starts"].add((r.date, r.competition))
        if r.place and r.round in ("", "финал"):
            y["wins"] += r.place == 1
            y["podiums"] += r.place in (2, 3)
        if r.value is None or r.hand_timed:       # ручное время — только в списке результатов
            continue
        d = by_disc.setdefault(r.discipline.code, {"code": r.discipline.code, "name": r.discipline.name,
                                                   "lower": r.discipline.lower_is_better, "unit": r.discipline.unit,
                                                   "order": r.discipline.sort_order, "res": []})
        regular = not (r.wind_assisted or r.implement)
        d["res"].append([r.date.isoformat(), float(r.value), int(regular)])
        # для графика сезона: результат как в протоколе, соревнование, раунд, снаряд, ветер и место — в подсказке
        d.setdefault("full", []).append([r.date.isoformat(), float(r.value), int(regular), r.result, r.competition[:90],
                                         r.round, r.implement, _wind(r.wind), r.place or 0])
    disciplines = sorted((d for d in by_disc.values() if len(d["res"]) >= 3), key=lambda d: (-len(d["res"]), d["order"]))
    season_rows = [{"year": y["year"], "starts": len(y["starts"]), "wins": y["wins"], "podiums": y["podiums"]}
                   for y in sorted(seasons.values(), key=lambda y: y["year"])]
    by_season = [{"code": d["code"], "name": d["name"], "lower": d["lower"], "unit": d["unit"], "res": sorted(d["full"])}
                 for d in sorted(by_disc.values(), key=lambda d: (-len(d["res"]), d["order"]))]
    for d in by_disc.values():
        d.pop("full", None)
    return {"disciplines": disciplines, "seasons": season_rows, "by_season": by_season}


def implement_bests(results, pbs) -> list:
    """Лучшие результаты на невзрослых снарядах и барьерах (ядро 5 кг, молот 6 кг...): по одному на вид и снаряд.
    Снаряд, который уже стоит в ЛР этого вида, не повторяется. Ручное время и попутный ветер не берутся."""
    in_pb = {(p.discipline_id, p.implement) for p in pbs}
    best = {}
    for r in results:
        if not r.implement or r.value is None or r.hand_timed or r.wind_assisted:
            continue
        key = (r.discipline_id, r.implement)
        if key in in_pb:
            continue
        cur = best.get(key)
        if cur is None or (r.value < cur.value if r.discipline.lower_is_better else r.value > cur.value):
            best[key] = r
    from .services.protocol_results import implement_rank

    return sorted(best.values(), key=lambda r: (r.discipline.sort_order, -implement_rank(r.implement)))


def _mark_meet_records(starts) -> None:
    """Старт с рекордом турнира: r.meet_record — результат (эстафета отмечается у всех этапов команды)."""
    from apps.protocols.models import HeatEntry

    found = {}
    if starts:
        rows = (HeatEntry.objects.filter(meet_record=True, entry_row__entry_id__in={r.entry_id for r in starts})
                .values_list("entry_row_id", "entry_row__entry_id", "entry_row__event_id", "entry_row__relay_leg",
                             "result"))
        for row_id, entry_id, event_id, leg, result in rows:
            # эстафета: одна запись на команду, привязана к первому этапу
            found[("relay", entry_id, event_id) if leg is not None else row_id] = result.replace("*", "").strip()
    for r in starts:
        r.meet_record = found.get(("relay", r.entry_id, r.event_id) if r.relay_leg is not None else r.pk, "")


def _current(recent):
    """Действующий: есть результат за 2 года (recent — подзапрос по OuterRef("pk")) и не закончил выступать."""
    from django.db.models import BooleanField, Exists, ExpressionWrapper

    return ExpressionWrapper(Q(Exists(recent)) & Q(left_on__isnull=True), output_field=BooleanField())


# 10 минут (Дима 14.12.2026): карточки обходят роботы, 45 тыс. открытий в неделю = 64% времени сервера
@guest_cache(window=600, keep=600)
def detail(request, pk):
    athlete = get_object_or_404(
        Athlete.objects.select_related("region", "region2", "school", "school2").prefetch_related(
            "coaches", "main_disciplines"),
        pk=pk,
    )
    if athlete.is_guest:
        raise Http404("Участник соревнования без заявок: карточки нет")
    if not sees_all(request.user) and not Athlete.objects.filter(pk=athlete.pk).filter(has_results_q()).exists():
        raise Http404("У спортсмена ещё нет результатов")
    from .services.medals import medals
    from .services.wa_points import best_points

    pbs = list(athlete.personalbests.select_related("discipline").order_by("discipline__sort_order"))
    for p in pbs:
        p.wa_points = best_points(p, athlete)
    # сначала виды с очками WA (больше — выше), затем без очков по алфавиту
    pbs.sort(key=lambda p: (0, -p.wa_points, "") if p.wa_points else (1, 0, p.discipline.name.lower()))
    top_wa = max((p for p in pbs if p.wa_points), key=lambda p: p.wa_points, default=None)
    sbs = athlete.seasonbests.select_related("discipline").order_by("-season", "discipline__sort_order")
    starts = (
        # только опубликованные соревнования: черновики и тестовые в карточку не попадают
        EntryRow.objects.filter(athlete=athlete, entry__competition__published=True, entry__competition__is_test=False)
        .exclude(status__in=EntryRow.NOT_ENTERED)
        .exclude(entry__status__in=["draft", "withdrawn", "rejected"])
        .select_related("event__discipline", "event__age_group", "entry__competition")
        .order_by("-entry__competition__start_date")
    )
    starts = list(starts)
    _mark_meet_records(starts)
    # Результаты из архивных протоколов по сезонам: свежий сезон раскрыт
    from .services.record_marks import mark_records

    results = list(athlete.protocol_results.select_related("discipline").order_by("-date", "discipline__sort_order", "pk"))
    sbs = list(sbs)
    mark_records(athlete, pbs, sbs, results)
    from .services.top_results import top_results

    top_mode, top = top_results(athlete, results, [d.code for d in athlete.main_disciplines.all()])
    # многоборье одной строкой: сумма, виды раскрываются под ней
    from apps.competitions.models import Discipline

    from .services.combined_rows import group_combined

    names = dict(Discipline.objects.filter(group="combined").values_list("code", "name"))
    seasons = {}
    for r in group_combined(results, athlete.sex, names):
        seasons.setdefault(r.date.year, []).append(r)
    return render(request, "athletes/detail.html", {
        "early_schools": [h.school for h in athlete.school_history.filter(kind="early").select_related("school")],
        "athlete": athlete, "pbs": pbs, "sbs": sbs, "top_wa": top_wa, "pb_implements": implement_bests(results, pbs),
        "medals": medals(athlete.achievements.all(), female=athlete.sex == "F"),
        "sb_chart": _sb_chart(athlete, sbs, results),
        "pb_hand": any(p.hand_timed for p in pbs), "sb_hand": any(s.hand_timed for s in sbs), "starts": starts, "result_seasons": list(seasons.items()),
        "sb_years": sorted({s.season for s in sbs}, reverse=True), "top": top, "top_mode": top_mode, "top_has_wind": any(r.wind is not None for r in top),
        "analytics": _analytics(results),
    })


def coach(request, pk):
    from datetime import timedelta
    from django.db.models import Exists, OuterRef

    coach = get_object_or_404(Coach.objects.select_related("school__region"), pk=pk)
    recent = ProtocolResult.objects.filter(athlete=OuterRef("pk"),
                                           date__gte=timezone.localdate() - timedelta(days=730))
    base = public(coach.athletes.exclude(status=Athlete.Status.ARCHIVED), request.user).select_related(
        "region", "region2", "school")
    now = list(base.annotate(current=_current(recent)).filter(current=True)
               .order_by("last_name", "first_name"))
    now_ids = {a.pk for a in now}
    past = [a for a in base.annotate(current=_current(recent)).order_by("last_name", "first_name")
            if a.pk not in now_ids]
    return render(request, "athletes/coach.html", {"coach": coach, "now": now, "past": past})


def schools(request):
    """Спортивные учреждения: по областям, с числом действующих и бывших воспитанников."""
    from django.db.models import Count

    qs = (SportsSchool.objects.select_related("region")
          .annotate(n=Count("history__athlete", distinct=True)).order_by("region__name", "name"))
    region = request.GET.get("region", "")
    if int_param(region):
        qs = qs.filter(region_id=int_param(region))
    return render(request, "athletes/schools.html", {
        "schools": qs, "region": region, "regions": Region.objects.filter(sportsschool__isnull=False).distinct()})


def school(request, pk):
    """Страница учреждения: кто выступает за него сейчас и кто в нём занимался."""
    from datetime import timedelta

    from django.db.models import Exists, OuterRef

    s = get_object_or_404(SportsSchool.objects.select_related("region"), pk=pk)
    recent = ProtocolResult.objects.filter(athlete=OuterRef("pk"),
                                           date__gte=timezone.localdate() - timedelta(days=730))
    base = public(Athlete.objects.exclude(status=Athlete.Status.ARCHIVED), request.user).select_related(
        "region", "region2", "school")
    now = list(base.filter(Q(school=s) | Q(school2=s)).annotate(current=_current(recent)).filter(current=True)
               .order_by("last_name", "first_name"))
    now_ids = {a.pk for a in now}
    hist = {h.athlete_id: h for h in AthleteSchool.objects.filter(school=s).order_by("kind")}
    past = [a for a in base.filter(Q(pk__in=hist) | Q(school=s) | Q(school2=s)).annotate(current=_current(recent))
            .order_by("last_name", "first_name") if a.pk not in now_ids]
    for a in past:
        a.hist = hist.get(a.pk)
    return render(request, "athletes/school.html", {"school": s, "now": now, "past": past})


def coaches(request):
    q = request.GET.get("q", "").strip()
    qs = Coach.objects.select_related("school")
    if q:
        qs = qs.filter(Q(last_name__icontains=q) | Q(last_name__icontains=q.capitalize()))
    page = paginate(request, qs, 50)
    return render(request, "athletes/coaches.html", {"page": page, "q": q, "query": urlencode({"q": q}) if q else ""})



def veterans(request):
    """Раздел «Ветераны»: лучшие результаты по группам 35-39 … 90+, рейтинг по абсолютному результату (WMA),
    чемпионаты ветеранов на портале и в архиве."""
    from apps.competitions.models import Competition

    from .models import ArchiveCompetition
    from .services import veterans as V

    tab = request.GET.get("t", "best")
    if tab not in ("best", "rating", "events"):
        tab = "best"
    sex = request.GET.get("s", "M") if request.GET.get("s") in ("M", "F") else "M"
    indoor = request.GET.get("v") != "out"
    ctx = {"tab": tab, "sex": sex, "indoor": indoor, "v": "in" if indoor else "out",
           "sexes": [("M", "Мужчины"), ("F", "Женщины")], "venues": [("in", "Зал"), ("out", "Стадион")]}
    if tab == "events":
        ctx["portal"] = Competition.objects.filter(masters=True).order_by("-start_date")
        ctx["archive"] = ArchiveCompetition.objects.filter(name__icontains="ветеран").order_by("-start_date")
        return render(request, "athletes/veterans.html", ctx)
    items = V.rows(sex, indoor)
    if tab == "best":
        ctx["blocks"] = V.best_by_group(items)
    else:
        ctx["disciplines"] = V.disciplines(items)
        ctx["years"] = V.years(items)
        try:
            discipline = int(request.GET.get("d", ""))
        except ValueError:
            discipline = ctx["disciplines"][0][0] if ctx["disciplines"] else 0
        year = request.GET.get("y", "")
        year = int(year) if year.isdigit() else (ctx["years"][0] if ctx["years"] else None)
        if request.GET.get("y") == "all":
            year = None
        ctx.update({"discipline": discipline, "year": year,
                    "rating": V.rating(items, discipline, year)})
    return render(request, "athletes/veterans.html", ctx)


def records(request):
    """Рекорды Республики Беларусь: список (рекорды, ВНД по возрастам) и пол."""
    from .models import NationalRecord

    category = request.GET.get("c", "RB")
    sex = request.GET.get("s", "M")
    if category not in dict(NationalRecord.Category.choices):
        category = "RB"
    if sex not in ("M", "F", "X"):
        sex = "M"
    rows = NationalRecord.objects.filter(category=category, sex=sex).select_related("discipline").order_by(
        "discipline__sort_order", "variant", "source_name")
    return render(request, "athletes/records.html", {
        "rows": rows, "category": category, "sex": sex, "categories": NationalRecord.Category.choices,
        "sexes": [("M", "Мужчины"), ("F", "Женщины"), ("X", "Микс")]})
