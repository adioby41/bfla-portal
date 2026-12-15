from collections import Counter
import random
from decimal import Decimal
from datetime import timedelta
from pathlib import Path
from urllib.parse import quote

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from apps.accounts.roles import can_manage, is_federation_admin, is_organizer
from apps.athletes.services import portal_results, records
from apps.lynx.services.lif_apply import apply_lif
from apps.competitions.models import Competition, CompetitionEvent

from .models import Heat, HeatEntry, ProtocolIssue
from .services import documents, meet_records, results, results_apply, start_lists
from .services.naming import event_titles
from apps.competitions.services import rounds as round_service
from .services import advance
from .services.pdf import PdfUnavailable, render_pdf


def _organizer(request, obj=None):
    if not is_organizer(request.user):
        raise PermissionDenied("Только для организатора")
    if obj is not None and not can_manage(request.user, obj):
        raise PermissionDenied("Это соревнование ведёт другой секретарь")


def _start_changed(competition_id) -> None:
    """Старт поменялся: PDF стартовых для публики пересобираются в фоне."""
    from .services import published as _published

    _published.schedule(competition_id)


def _event_block(event: CompetitionEvent) -> dict:
    title, _ = event_titles(event)
    heats = list(
        event.heats.prefetch_related("entries__athlete__region", "entries__athlete__region2",
                                     "entries__athlete__school", "entries__entry_row")
    )
    school_teams = event.competition.school_teams
    for heat in heats:
        for item in heat.entries.all():
            item.affiliation = item.entry_row.affiliation(event.competition)
            if school_teams:
                item.region_text = item.entry_row.region_text(event.competition)
    record = records.record_for_event(event)
    meet_row = meet_records.box_row(meet_records.record_for_event(event))
    meet_box = [meet_row] if meet_row else []
    bar_heights = results_apply.clean_heights(event.bar_heights)
    cols = bar_heights + [""] * 5 if bar_heights else [""] * 14        # все высоты по плану и пустые, чтобы вести дальше
    pbs, sbs = records.athlete_bests(event, {i.athlete_id for h in heats for i in h.entries.all()})
    for heat in heats:
        for item in heat.entries.all():
            item.pb, item.sb = pbs.get(item.athlete_id, ""), sbs.get(item.athlete_id, "")
    return {"event": event, "title": title, "heats": heats, "group": event.discipline.group,
            "record": records.shown_record_text(event), "season_best": records.season_best_text(event),
            "records_box": records.records_box(event, record) + meet_box, "advance_lines": advance.advance_lines(event),
            "round_name": advance.first_round_name(event),
            "record_label": ("Рек. РБ" if record is None or record.category == "RB" else f"Рек. РБ {record.category}"),
            "show_reaction": bool(event.discipline.group in ("run", "hurdles") and event.discipline.distance_m
                                  and event.discipline.distance_m <= 400),
            "wind_applies": bool(event.discipline.group in ("run", "hurdles") and event.discipline.distance_m
                                 and event.discipline.distance_m <= 200 and not event.competition.is_indoor),
            "attempt_cols": range(1, 7), "bar_heights": bar_heights, "height_cols": cols,
            "wind_field": bool(event.discipline.group == "jump_h" and not event.competition.is_indoor),
            "is_pole": event.discipline.code == "pole-vault",
            "hj_cell_mm": round(min(4.6, 112 / (len(cols) * 3)), 2), "height_small": len(cols) > 12, "is_field": event.discipline.group in
            ("jump_h", "jump_v", "throw"), "lanes": start_lists.event_lanes(event),
            "has_lanes": bool(start_lists.event_lanes(event)),
            "start_mode_choice": bool(event.discipline.group in ("run", "hurdles") and event.discipline.distance_m
                                      and 300 <= event.discipline.distance_m <= 1000),
            "default_has_lanes": bool(start_lists.default_lanes(event)),
            "start_mode": "" if event.lanes is None else ("lanes" if event.lanes else "common")}


@login_required
def start_overview(request, competition_id):
    from .services import judge_forms

    competition = get_object_or_404(Competition, pk=competition_id)
    _organizer(request, competition)
    events = (
        competition.events.select_related("discipline", "age_group")
        .prefetch_related("heats__entries")
        .order_by("start_at", "lynx_number", "discipline__sort_order")
    )
    rows_count: dict[int, int] = {}
    for row in start_lists.start_rows(competition):
        rows_count[row.event_id] = rows_count.get(row.event_id, 0) + 1
    days: dict = {}
    for event in events:
        event.title = event_titles(event)[0]
        event.n_entered = rows_count.get(event.id, 0)
        event.n_started = sum(h.entries.count() for h in event.heats.all())
        event.problems = advance.setup_problems(event)
        event.forms = judge_forms.event_forms(event)
        items = round_service.rows(event) if event.multi_round else []
        if not items:
            items = [{"start": event.start_at, "label": "", "key": None}]
        for n, item in enumerate(items):
            key = item["key"]
            heats = [h for h in event.heats.all() if (h.round, h.name) == key] if isinstance(key, tuple) else \
                list(event.heats.all())
            round_number = key[0] if isinstance(key, tuple) else None
            row = {"event": event, "start": item["start"], "label": item["label"], "first": n == 0,
                   "heats": len(heats), "formed": bool(heats), "round": round_number,
                   "started": sum(h.entries.count() for h in heats)}
            day = timezone.localtime(item["start"]).date() if item["start"] else None
            days.setdefault(day, []).append(row)
    days = {d: sorted(r, key=lambda x: (x["start"] is None, x["start"])) for d, r in
            sorted(days.items(), key=lambda kv: (kv[0] is None, kv[0]))}
    formed = start_lists.start_formed(competition)
    from .services.judge_forms import GENERIC_FORMS

    return render(request, "protocols/start_overview.html", {
        "judge_forms_generic": GENERIC_FORMS + [("td", "Чек-лист ТД"), ("referee", "Чек-лист рефери")],
        "competition": competition, "days": days, "start_formed": formed,
        "can_rebuild": is_federation_admin(request.user),
        "unformed": len(start_lists.unformed_events(competition)) if formed else 0})


@login_required
def print_center(request, competition_id):
    """Печать (Дима, 11.12.2026): стартовые, технические и бланки судей на весь день, по видам и общие бланки."""
    from .services import judge_forms

    competition = get_object_or_404(Competition, pk=competition_id)
    _organizer(request, competition)
    events = (competition.events.select_related("discipline", "age_group")
              .filter(heats__isnull=False).distinct().order_by("start_at", "lynx_number", "discipline__sort_order"))
    days: dict = {}
    for event in events:
        event.title = event_titles(event)[0]
        event.forms = judge_forms.event_forms(event)
        day = timezone.localtime(event.start_at).date() if event.start_at else None
        days.setdefault(day, []).append(event)
    days = dict(sorted(days.items(), key=lambda kv: (kv[0] is None, kv[0])))
    # колонки бланков: только те, что есть у видов соревнования, в постоянном порядке
    order = ["sector", "personal", "implements", "edm", "relay"]
    titles = {"sector": "Проверка сектора", "personal": "Личные снаряды, шесты", "implements": "Проверка снарядов",
              "edm": "EDM", "relay": "Порядок этапов"}
    present = {k for evs in days.values() for e in evs for k, _ in e.forms}
    columns = [(k, titles[k]) for k in order if k in present]
    for evs in days.values():
        for e in evs:
            mine = dict(e.forms)
            e.cells = [(k, mine.get(k, "")) for k, _ in columns]
    return render(request, "protocols/print_center.html", {
        "competition": competition, "days": days, "columns": columns,
        "generic": judge_forms.GENERIC_FORMS + [("td", "Чек-лист ТД"), ("referee", "Чек-лист рефери")]})


@login_required
def results_overview(request, competition_id):
    """Раздел «Результаты»: по каждому виду состояние, утверждение, правка; командный зачёт; скачивание протоколов."""
    competition = get_object_or_404(Competition, pk=competition_id)
    _organizer(request, competition)
    events = (competition.events.select_related("discipline", "age_group")
              .prefetch_related("heats__entries").order_by("start_at", "lynx_number", "discipline__sort_order"))
    days: dict = {}
    official = 0
    total = 0
    for event in events:
        total += 1
        event.title = event_titles(event)[0]
        items = [i for h in event.heats.all() for i in h.entries.all()]
        event.n_total = len(items)
        event.n_done = sum(1 for i in items if i.result_value is not None or i.status or i.attempts)
        event.rounds = sorted({h.get_round_display() if event.multi_round else "" for h in event.heats.all()} - {""})
        last_items = [i for h in event.heats.all() if h.round == advance.last_round(event) for i in h.entries.all()]
        event.n_total = len(last_items) if event.multi_round else len(items)
        event.n_done = sum(1 for i in (last_items if event.multi_round else items)
                           if i.result_value is not None or i.status or i.attempts)
        event.ready = bool(last_items or items) and event.n_done == event.n_total
        event.round_official = bool(event.results_official_at) and (
            event.official_round is None or event.official_round == advance.last_round(event))
        official += event.round_official
        key = timezone.localtime(event.start_at).date() if event.start_at else None
        days.setdefault(key, []).append(event)
    team = []
    if competition.team_scoring:
        from apps.scoring.services import standings as team_standings

        totals, _ = team_standings.standings(competition)
        team = [{"rank": t.rank, "team": t.team, "total": t.total} for t in totals]
    return render(request, "protocols/results_overview.html", {
        "competition": competition, "days": days, "team": team, "official": official, "total": total})


@login_required
@require_POST
def confirm_results(request, event_id):
    """Секретарь утверждает результаты круга: после этого они видны публике, а следующий круг формируется по правилам."""
    event = get_object_or_404(CompetitionEvent.objects.select_related("discipline", "competition"), pk=event_id)
    _organizer(request, event)
    from apps.protocols.services import approval

    action = request.POST.get("action")
    if action == "review":
        if not event.results_official_at or event.review_at:
            messages.error(request, "Пересмотр открывается только у утверждённого вида.")
        else:
            approval.start_review(event)
            _review_changed(event)
            messages.warning(request, "Вид на пересмотре: правка открыта, все видят статус «Пересмотр». "
                                      "После решения по протесту утвердите вид снова.")
        return redirect("protocols:results_overview", competition_id=event.competition_id)
    if action == "withdraw":                                # старая кнопка, в интерфейсе её больше нет
        event.results_official_at = None
        event.official_round = None
        event.review_at, event.review_hash, event.official_amended = None, "", False
        event.save(update_fields=["results_official_at", "official_round", "review_at", "review_hash",
                                  "official_amended"])
        portal_results.sync_event_safely(event)          # из карточек спортсменов тоже убираются
        from apps.protocols.services import published as _published
        _published.schedule(event.competition_id)          # итоговый PDF собирается в фоне
        messages.info(request, "Утверждение снято: результаты вида скрыты с публичной страницы.")
    else:
        _confirm_event(request, event)
    return redirect("protocols:results_overview", competition_id=event.competition_id)


def _review_changed(event) -> None:
    """Статус «Пересмотр» сразу виден зрителям онлайна и вкладки «Результаты»."""
    from apps.lynx.services import push

    try:
        push.notify(event.competition_id, {"t": "tables"}, event_id=event.pk)
    except Exception:  # noqa: BLE001  онлайн обновится сам по таймеру
        pass


def _confirm_event(request, event) -> None:
    last = advance.last_round(event)
    if last is not None:
        results_apply.mark_absent(event, last)      # без единой отметки: DNS
    from apps.protocols.services import approval

    if event.review_at:
        changed = approval.finish_review(event, timezone.now())   # без правок: прежнее время утверждения
        event.official_round = last
        event.save(update_fields=["results_official_at", "official_round", "review_at", "review_hash",
                                  "official_amended"])
        portal_results.sync_event_safely(event)
        from apps.protocols.services import published as _published
        _published.schedule(event.competition_id)
        _review_changed(event)
        messages.success(request, "Пересмотр закрыт: результаты утверждены с правками." if changed else
                         "Пересмотр закрыт без правок: действует первоначальное утверждение.")
        return
    event.results_official_at = timezone.now()
    event.official_amended = False
    event.official_round = last
    event.save(update_fields=["results_official_at", "official_round", "official_amended"])
    text = advance.after_confirm(event)
    portal_results.sync_event_safely(event)              # в «Результаты» карточек, ЛР и СБ
    from apps.protocols.services import published as _published
    _published.schedule(event.competition_id)          # итоговый PDF собирается в фоне
    messages.success(request, "Результаты утверждены и опубликованы." + (f" {text}" if text else ""))


@login_required
@require_POST
def confirm_all_results(request, competition_id):
    competition = get_object_or_404(Competition, pk=competition_id)
    _organizer(request, competition)
    count = 0
    for event in competition.events.select_related("discipline", "competition").prefetch_related("heats__entries"):
        last = advance.last_round(event)
        if last is None or event.official_round == last or (event.results_official_at and event.official_round is None):
            continue
        items = [i for h in event.heats.all() if h.round == last for i in h.entries.all()]
        if items and all(i.result_value is not None or i.status or i.attempts for i in items):
            _confirm_event(request, event)
            count += 1
    messages.success(request, f"Утверждено видов: {count}. Виды с незаполненными результатами пропущены.")
    return redirect("protocols:results_overview", competition_id=competition.pk)


@login_required
@require_POST
def build(request, competition_id):
    competition = get_object_or_404(Competition, pk=competition_id)
    _organizer(request, competition)
    blocked = start_lists.blocked_events(competition)
    # Секретарь формирует старт один раз: повторное нажатие не перемешивает готовые забеги, а только досоздаёт
    # виды, которых не было. Пересобрать всё заново может администратор федерации.
    only_new = start_lists.start_formed(competition) and not is_federation_admin(request.user)
    if competition.is_open_mode:
        # без заявок забеги приходят из списка секретаря или из Lynx: готовые не перемешиваем никогда
        only_new = True
    if only_new and not start_lists.unformed_events(competition):
        messages.info(request, "Старт уже сформирован. Заново его формирует только администратор федерации; "
                               "отдельный вид можно пережеребить на его странице.")
        return redirect("protocols:start", competition_id=competition.pk)
    kept = [] if only_new else start_lists.protected_events(competition)
    try:
        total = start_lists.build_start(competition, enforce=True, only_new=only_new)
    except ValueError as error:
        messages.error(request, f"Старт не сформирован: {error}. Расширьте диапазон номеров в настройках соревнования.")
        return redirect("protocols:start", competition_id=competition.pk)
    if only_new:
        messages.success(request, f"Досформированы недостающие виды: забегов и потоков {total}. Готовые забеги не менялись.")
    else:
        messages.success(request, f"Старт сформирован: забегов и потоков {total}. Нагрудные номера выданы.")
    if kept:
        names = "; ".join(event_titles(e)[0] for e in kept)
        messages.warning(request, f"Не пересобраны виды, где уже есть результаты или следующий круг: {names}.")
    if blocked:
        names = "; ".join(f"{event_titles(e)[0]} ({', '.join(p)})" for e, p in blocked)
        messages.error(request, f"Не сформирован старт видов, где не всё настроено: {names}.")
    return redirect("protocols:start", competition_id=competition.pk)


@login_required
@require_POST
def publish_start(request, competition_id):
    """Секретарь открывает стартовые протоколы всем (вкладка «Старт» на странице соревнования) или снимает их."""
    competition = get_object_or_404(Competition, pk=competition_id)
    _organizer(request, competition)
    if request.POST.get("action") == "hide":
        competition.start_published_at = None
        messages.info(request, "Стартовые протоколы сняты с публикации.")
    elif not Heat.objects.filter(event__competition=competition).exists():
        messages.error(request, "Сначала сформируйте старт.")
        return redirect("protocols:start", competition_id=competition.pk)
    else:
        competition.start_published_at = timezone.now()
        messages.success(request, "Стартовые протоколы опубликованы: вкладка «Старт» на странице соревнования. "
                                  "Следующие круги появляются там сами, когда формируются.")
    competition.save(update_fields=["start_published_at"])
    return redirect("protocols:start", competition_id=competition.pk)


def public_start_days(competition, event=None) -> dict:
    """Опубликованный старт по дням: вид, забеги, дорожка или порядок, номер, спортсмен, принадлежность.
    event — только один вид (страница вида)."""
    heats = Heat.objects.filter(event__competition=competition)
    if event is not None:
        heats = heats.filter(event=event)
    heats = (heats
             .select_related("event__discipline", "event__age_group", "event__competition")
             .prefetch_related("entries__athlete__region", "entries__athlete__region2", "entries__athlete__school",
                               "entries__entry_row__region", "entries__entry_row__region2")
             .order_by("start_at", "event__lynx_number", "round", "number"))
    heats = list(heats)
    # Сколько забегов в круге: Heat.label иначе спрашивает базу на каждый забег
    per_round = Counter((h.event_id, h.round) for h in heats)
    per_event = Counter(h.event_id for h in heats)
    blocks: dict = {}
    for heat in heats:
        heat.round_heats, heat.event_heats = per_round[(heat.event_id, heat.round)], per_event[heat.event_id]
        event = heat.event
        block = blocks.get((event.pk, heat.round))
        if block is None:
            title = event_titles(event)[0]
            round_name = advance.round_name(event, heat.round) if event.multi_round else ""
            block = blocks[(event.pk, heat.round)] = {
                "event": event, "title": title, "round_name": round_name, "start": heat.start_at, "heats": [],
                "has_lanes": bool(start_lists.event_lanes(event)),
            "start_mode_choice": bool(event.discipline.group in ("run", "hurdles") and event.discipline.distance_m
                                      and 300 <= event.discipline.distance_m <= 1000),
            "default_has_lanes": bool(start_lists.default_lanes(event)),
            "start_mode": "" if event.lanes is None else ("lanes" if event.lanes else "common")}
        items = sorted(heat.entries.all(), key=lambda i: i.position)
        for item in items:
            if item.entry_row.athlete_id == item.athlete_id:
                item.entry_row.athlete = item.athlete          # уже загружен с областями: без запроса на строку
            item.affiliation = item.entry_row.affiliation(competition)
        block["heats"].append({"heat": heat, "items": items})
    days: dict = {}
    for block in sorted(blocks.values(), key=lambda b: (b["start"] is None, b["start"], b["event"].pk)):
        day = timezone.localtime(block["start"]).date() if block["start"] else None
        days.setdefault(day, []).append(block)
    return days


@login_required
def event_start(request, event_id):
    event = get_object_or_404(CompetitionEvent.objects.select_related("competition", "discipline", "age_group"),
                              pk=event_id)
    _organizer(request, event)
    context = _event_block(event)
    context["competition"] = event.competition
    if event.discipline.group in ("run", "walk", "steeple"):
        context["joint_choices"] = [e for e in event.competition.events.select_related("discipline", "age_group")
                                    if e.pk != event.pk and e.discipline.group == event.discipline.group
                                    and not e.joint_with_id]
    tiers = advance.rules(event)
    by_dest = {t["dest"]: t for t in tiers}
    if "finalA" in by_dest or "finalB" in by_dest:
        mode = "two"
    elif "semi" in by_dest:
        mode = "semi"
    else:
        mode = "final" if tiers else ""
    context["rule_mode"] = mode
    context["is_tech"] = event.discipline.group in advance.TECH
    context["tech_rule"] = by_dest.get("final", {})
    context["problems"] = advance.setup_problems(event)
    from .services import round_draft

    context["round_draft"] = round_draft.current(event)
    plan = round_service.plan(event)
    context["plan_mode"] = bool(plan)
    context["missing_rules"] = advance.planned_without_rules(event)
    if plan:
        names = {"semi": "semi", "final": "final", "finalA": "a", "finalB": "b"}
        context["plan_panels"] = [
            ({"name": names[p["dest"]], **by_dest.get(p["dest"], {})},
             f"{advance.DEST[p['dest']]}: {p.get('day', '')[8:10]}.{p.get('day', '')[5:7]} в {p.get('time', '')}. "
             "Сколько проходит из предыдущего круга")
            for p in plan]
    days = _program_days(event.competition)
    own_day = timezone.localtime(event.start_at).date().isoformat() if event.start_at else ""
    context["rule_days"] = [(d.isoformat(), f"{d:%d.%m} ({['пн', 'вт', 'ср', 'чт', 'пт', 'сб', 'вс'][d.weekday()]})")
                            for d in days]
    context["rule_own_day"] = own_day
    context["rule_panels"] = [
        ({"mode": "semi", "name": "semi", **by_dest.get("semi", {})}, "Полуфинал"),
        ({"mode": "final", "name": "final", **by_dest.get("final", {})}, "Финал"),
        ({"mode": "two", "name": "a", **by_dest.get("finalA", {})}, "Финал А: самые сильные"),
        ({"mode": "two", "name": "b", **by_dest.get("finalB", {})}, "Финал Б: следующие после Финала А"),
    ]
    return render(request, "protocols/event_start.html", context)


@login_required
@require_POST
def redraw_event(request, event_id):
    event = get_object_or_404(CompetitionEvent.objects.select_related("competition", "discipline"), pk=event_id)
    _organizer(request, event)
    problems = advance.setup_problems(event)
    if problems:
        messages.error(request, "Старт вида не формируется: " + ", ".join(problems) + ".")
        return redirect("protocols:event", event_id=event.pk)
    if start_lists.has_results(event):
        messages.error(request, "В виде уже есть результаты или следующий круг: жеребьёвка заново их сотрёт. "
                                "Поправьте забеги и дорожки вручную.")
        return redirect("protocols:event", event_id=event.pk)
    rows = [r for r in start_lists.start_rows(event.competition) if r.event_id == event.id]
    start_lists.build_event(event, rows, random.Random())
    messages.success(request, "Жеребьёвка вида проведена заново.")
    return redirect("protocols:event", event_id=event.pk)


@login_required
@require_POST
def set_start_mode(request, event_id):
    """Старт вида по дорожкам или общий (Дима, 11.12.2026: 500–800 м бегут по-разному, от этого «Дор» или «Пор»).
    Без результатов вид сразу жеребьётся заново."""
    event = get_object_or_404(CompetitionEvent.objects.select_related("competition", "discipline"), pk=event_id)
    _organizer(request, event)
    mode = request.POST.get("mode", "")
    event.lanes = {"lanes": start_lists.lane_choice(event), "common": 0}.get(mode)
    event.save(update_fields=["lanes"])
    text = "по дорожкам" if start_lists.event_lanes(event) else "общим стартом"
    if not event.heats.exists():
        messages.success(request, f"Вид бежит {text}.")
    elif start_lists.has_results(event):
        messages.warning(request, f"Вид бежит {text}. В виде уже есть результаты, поэтому забеги не пережеребьёвывались: "
                                  "поправьте дорожки вручную.")
    else:
        rows = [r for r in start_lists.start_rows(event.competition) if r.event_id == event.id]
        if rows:
            start_lists.build_event(event, rows, random.Random())
            messages.success(request, f"Вид бежит {text}, жеребьёвка проведена заново.")
        else:
            messages.success(request, f"Вид бежит {text}.")
    return redirect("protocols:event", event_id=event.pk)


PART_CODES = {"к": "k", "л": "l", "в/к": "vk", "вк": "vk"}


def set_event_affiliation(row, aff: str, part: str) -> str | None:
    """Правка секретаря: принадлежность в виде «Могилевская-г.Минск» и участие по областям «к», «л/к».
    Пустая принадлежность — как у спортсмена. Возвращает текст ошибки или None."""
    from apps.accounts.models import Region
    from apps.accounts.services.regions import split_affiliation

    aff, part = aff.strip(), part.strip().lower().replace(" ", "")
    if not aff:
        row.region, row.region2, row.region_part, row.region2_part, row.region_manual = None, None, "", "", False
    else:
        try:
            names = [n for n in split_affiliation(aff) if n]
        except ValueError as e:
            return f"{row.athlete}: {e}"
        regions = []
        for name in names:
            region = Region.objects.filter(name__iexact=name).first()
            if region is None:
                return f"{row.athlete}: нет области «{name}»"
            regions.append(region)
        row.region, row.region2 = regions[0], regions[1] if len(regions) > 1 else None
        row.region_manual = True
    if part:
        codes = [PART_CODES.get(p) for p in part.split("/")] if part not in PART_CODES else [PART_CODES[part]]
        if None in codes or len(codes) > 2:
            return f"{row.athlete}: участие пишется «к», «л», «в/к» или «л/к»"
        if row.region_id:
            row.region_part = codes[0]
            row.region2_part = (codes[1] if len(codes) > 1 else codes[0]) if row.region2_id else ""
        else:
            row.participation = codes[0]
    row.save(update_fields=["region", "region2", "region_part", "region2_part", "region_manual", "participation"])
    return None


@login_required
@require_POST
def move_entries(request, event_id):
    """Ручная правка: забег и дорожка (порядок) для каждого участника."""
    event = get_object_or_404(CompetitionEvent, pk=event_id)
    _organizer(request, event)
    first = min(event.heats.values_list("round", flat=True), default=Heat.Round.FINAL)
    heats = {h.number: h for h in event.heats.filter(round=first)}
    round_ = first
    with transaction.atomic():
        for item in HeatEntry.objects.filter(heat__event=event, heat__round=first):
            heat_no = request.POST.get(f"heat-{item.pk}", "")
            pos = request.POST.get(f"pos-{item.pk}", "")
            if heat_no.isdecimal() and int(heat_no) > 0:
                number = int(heat_no)
                if number not in heats:
                    start_at = event.start_at + timedelta(minutes=event.heat_interval * (number - 1)) \
                        if event.start_at else None
                    heats[number] = Heat.objects.create(event=event, round=round_, number=number, start_at=start_at)
                item.heat = heats[number]
            if pos.isdecimal() and int(pos) > 0:
                item.position = int(pos)
            item.save(update_fields=["heat", "position"])
        errors = []
        for item in HeatEntry.objects.filter(heat__event=event).select_related("entry_row__athlete", "entry_row__region",
                                                                            "entry_row__region2", "entry_row__event__competition"):
            if f"aff-{item.pk}" not in request.POST:
                continue
            aff, part = request.POST.get(f"aff-{item.pk}", ""), request.POST.get(f"part-{item.pk}", "")
            row = item.entry_row
            if aff.strip() == row.affiliation(event.competition) and part.strip() == row.part_label:
                continue
            error = set_event_affiliation(row, aff, part)
            if error:
                errors.append(error)
        for error in errors:
            messages.error(request, error)
        Heat.objects.filter(event=event, round=first, entries__isnull=True).delete()
        if event.heats.filter(round=first).count() > 1 and first == Heat.Round.FINAL and event.heats.count() == event.heats.filter(round=first).count():
            event.heats.update(round=Heat.Round.HEATS)
    messages.success(request, "Изменения сохранены.")
    return redirect("protocols:event", event_id=event.pk)


@login_required
@require_POST
def set_joint(request, event_id):
    """Общий старт: вид идёт одним забегом с другим видом (ходьба мужчины и женщины, марафон). В Lynx один вид."""
    event = get_object_or_404(CompetitionEvent.objects.select_related("competition"), pk=event_id)
    _organizer(request, event)
    other_id = request.POST.get("joint_with", "")
    other = event.competition.events.filter(pk=other_id).exclude(pk=event.pk).first() if other_id.isdecimal() else None
    if other is not None and (other.joint_with_id or event.joint_events.exists()):
        messages.error(request, "Общий старт задаётся от одного основного вида: выберите основной вид без своего общего старта.")
        return redirect("protocols:event", event_id=event.pk)
    event.joint_with = other
    event.save(update_fields=["joint_with"])
    messages.success(request, f"Общий старт с видом «{other}»: в Lynx один забег, результаты раскладываются по видам."
                     if other else "Вид стартует отдельно.")
    return redirect("protocols:event", event_id=event.pk)


@login_required
@require_POST
def toggle_rounds(request, event_id):
    """Вид идёт в несколько кругов (забеги и финал, квалификация и финал) или в один."""
    event = get_object_or_404(CompetitionEvent, pk=event_id)
    _organizer(request, event)
    if event.multi_round and event.heats.exclude(round=min(event.heats.values_list("round", flat=True), default=3)).exists():
        messages.error(request, "Следующий круг уже сформирован: сначала пересоберите старт.")
        return redirect("protocols:event", event_id=event.pk)
    event.multi_round = not event.multi_round
    event.save(update_fields=["multi_round"])
    if event.multi_round:
        event.heats.filter(round=Heat.Round.FINAL).update(round=Heat.Round.HEATS)
    elif event.heats.count() == 1:
        event.heats.update(round=Heat.Round.FINAL)
    messages.success(request, "Вид пойдёт в несколько кругов." if event.multi_round else "Вид идёт одним кругом.")
    return redirect("protocols:event", event_id=event.pk)


@login_required
@require_POST
def set_heights(request, event_id):
    """Подъём высот в высоту и с шестом: списком или по шагу «от, до, шаг»; идёт в протоколы и в ввод результатов."""
    event = get_object_or_404(CompetitionEvent.objects.select_related("discipline"), pk=event_id)
    _organizer(request, event)
    if event.discipline.group != "jump_v":
        raise PermissionDenied("Подъём высот только для высоты и шеста")
    heights = results_apply.clean_heights(request.POST.get("heights", ""))
    start, end, step = (request.POST.get(k, "").strip().replace(",", ".") for k in ("from", "to", "step"))
    if start and end and step:
        try:
            lo, hi, st = Decimal(start), Decimal(end), Decimal(step) / (100 if Decimal(step) >= 1 else 1)
        except ArithmeticError:
            lo = hi = st = Decimal(0)
        if st > 0 and hi >= lo and (hi - lo) / st <= 60:
            value, generated = lo, []
            while value <= hi:
                generated.append(f"{value:.2f}")
                value += st
            heights = sorted(set(heights) | set(generated), key=Decimal)
    event.bar_heights = " ".join(heights)
    event.save(update_fields=["bar_heights"])
    messages.success(request, f"Подъём высот сохранён: {len(heights)}." if heights else "Подъём высот очищен.")
    return redirect("protocols:event", event_id=event.pk)


def _program_days(competition) -> list:
    """Дни, в которые у соревнования есть программа: по времени видов и забегов."""
    days = set()
    for e in competition.events.prefetch_related("heats"):
        if e.start_at:
            days.add(timezone.localtime(e.start_at).date())
        days |= {timezone.localtime(h.start_at).date() for h in e.heats.all() if h.start_at}
    return sorted(days)


@login_required
@require_POST
def set_advance(request, event_id):
    """Правила выхода: выбран режим (полуфинал, финал, два финала), для него заполняются «по месту» и «по времени»."""
    event = get_object_or_404(CompetitionEvent, pk=event_id)
    _organizer(request, event)

    def number(name):
        value = request.POST.get(name, "").strip()
        return int(value) if value.isdecimal() else 0

    program_days = {d.isoformat() for d in _program_days(event.competition)}
    mode = request.POST.get("mode", "")
    layout = {"semi": [("semi", "semi")], "final": [("final", "final")], "two": [("a", "finalA"), ("b", "finalB")]}
    if mode == "plan":                                   # круги заданы в программе: правило на каждый
        names = {"semi": "semi", "final": "final", "finalA": "a", "finalB": "b"}
        layout["plan"] = [(names[p["dest"]], p["dest"]) for p in round_service.plan(event)]
    out = []
    for name, dest in layout.get(mode, []):
        place, time = number(f"{name}-place"), number(f"{name}-time")
        start = request.POST.get(f"{name}-start", "").strip()
        standard = request.POST.get(f"{name}-standard", "").strip().replace(",", ".")
        if event.discipline.group in advance.TECH:             # в технике: количество в финале и квалификационный норматив
            place, time = number(f"{name}-count"), 0
        day = request.POST.get(f"{name}-day", "").strip()
        if day not in program_days:                      # только дни, в которых есть программа
            day = ""
        if place or time or standard:
            out.append({"dest": dest, "place": place, "time": time, "start": start, "day": day, "standard": standard})
    event.advance_rules = out
    event.advance_place = event.advance_time = None
    event.save(update_fields=["advance_rules", "advance_place", "advance_time"])
    messages.success(request, "Правила выхода сохранены, они печатаются в стартовом протоколе.")
    return redirect("protocols:event", event_id=event.pk)


@login_required
@require_POST
def build_by_rules(request, event_id):
    """Секретарь создаёт следующие круги по правилам выхода (полуфинал, финал или финалы А и Б)."""
    event = get_object_or_404(CompetitionEvent.objects.select_related("competition", "discipline", "age_group"),
                              pk=event_id)
    _organizer(request, event)
    try:
        count = advance.build_from_rules(event)
    except ValueError as error:
        messages.error(request, str(error))
        return redirect("protocols:results", event_id=event.pk)
    if count:
        messages.success(request, f"Следующий круг сформирован по правилам: прошли {count}. Файл lynx.evt обновлён, скачайте его заново.")
    else:
        messages.warning(request, "Никто не проходит: сначала внесите результаты прошлого круга.")
    return redirect("protocols:event", event_id=event.pk)


@login_required
@require_POST
def next_round(request, event_id):
    """Секретарь создаёт следующий круг из результатов прошлого: полуфинал, финал; в технике финал после квалификации."""
    event = get_object_or_404(CompetitionEvent.objects.select_related("competition", "discipline", "age_group"),
                              pk=event_id)
    _organizer(request, event)
    options = {int(k) for k, _ in advance.next_round_options(event)}
    try:
        to_round = int(request.POST.get("round", ""))
        by_place = int(request.POST.get("by_place", ""))
        by_time = int(request.POST.get("by_time", "0") or 0)
    except ValueError:
        to_round, by_place, by_time = 0, 0, 0
    if to_round not in options or by_place < 1:
        messages.error(request, "Выберите круг и сколько спортсменов проходит.")
        return redirect("protocols:results", event_id=event.pk)
    try:
        count = advance.build_next_round(event, to_round, by_place=by_place, by_time=by_time)
    except ValueError as error:
        messages.error(request, str(error))
        return redirect("protocols:results", event_id=event.pk)
    name = dict(Heat.Round.choices)[to_round]
    if count:
        messages.success(request, f"{name} сформирован: прошли {count}. Файл lynx.evt обновлён, скачайте его заново.")
    else:
        messages.warning(request, "Никто не проходит: сначала внесите результаты прошлого круга.")
    return redirect("protocols:event", event_id=event.pk)


@login_required
def lynx_evt(request, competition_id):
    competition = get_object_or_404(Competition, pk=competition_id)
    _organizer(request, competition)
    # Lynx на Windows с английской кодовой страницей читает UTF-8 без метки как однобайтовый текст («Ð¢ÑÐ¾ÐºÐ»Ð¸...»).
    # Проверено на настоящем FinishLynx: файл в UTF-16 (с меткой) читается верно, он и стоит по умолчанию.
    encodings = {"bom": "utf-8-sig", "utf16": "utf-16", "utf8": "utf-8", "cp1251": "cp1251"}
    enc = encodings.get(request.GET.get("enc", "utf16"), "utf-16")
    kind = request.GET.get("kind", "")
    text = start_lists.competition_evt(competition, minimal=request.GET.get("format") == "minimal", kind=kind,
                                       etiming=request.GET.get("style") == "etiming")
    if request.GET.get("eol", "crlf") == "crlf":
        text = text.replace("\n", "\r\n")  # как в файле производителя Lynx.evt
    content = text.encode(enc, errors="replace")
    response = HttpResponse(content, content_type="text/plain")
    name = {"track": "lynx-track.evt", "field": "lynx-field.evt", "verilynx": "lynx-verilynx.evt"}.get(kind, "lynx.evt")  # на ноутбуке файл называется lynx.evt
    response["Content-Disposition"] = f'attachment; filename="{name}"'
    return response


TEMPLATES = {
    ProtocolIssue.Kind.START: "protocols/start_pdf.html",
    ProtocolIssue.Kind.RESULTS: "protocols/results_pdf.html",
    ProtocolIssue.Kind.TECH: "protocols/tech_pdf.html",
}
FILE_PREFIX = {ProtocolIssue.Kind.START: "start", ProtocolIssue.Kind.RESULTS: "results",
               ProtocolIssue.Kind.TECH: "tech"}


def _hj_grid_widths(n: int) -> list:
    """Ширины таблицы «По прыжкам» (высота, шест) на портретной странице: порядок, №, фамилия,
    дата рождения, область и узкие колонки высот — как в протоколах ЧРБ."""
    fixed = [9, 8, None, 17, 22]
    free = 190 - sum(w for w in fixed if w) - 3 * (len(fixed) + n)
    hw = max(4, min(9, (free - 30) // max(n, 1)))    # 30 мм минимум на фамилию
    name = free - hw * n
    return [fixed[0], fixed[1], name, fixed[3], fixed[4]] + [hw] * n


def _result_widths(block, team: bool) -> list:
    """Ширины столбцов итогового протокола, мм: сумма с внутренними отступами равна ширине страницы.
    Все протоколы вертикальные (портрет), как в протоколах чемпионата РБ."""
    if block["is_field"]:
        if block.get("group") == "jump_v":
            # место, №, фамилия, дата рожд., область, результат, разряд [, участие, очки]
            fixed = [10, 9, None, 19, None, 15, 9] + ([7, 8] if team else [])
        else:
            # место, №, фамилия, дата рожд., область, результат, ветер лучшей попытки, разряд [, участие, очки]
            fixed = [10, 9, None, 19, None, 15, 11, 9] + ([7, 8] if team else [])
    else:
        react = block["show_reaction"]
        # место, дорожка, №, фамилия, принадлежность, дата, результат, разряд [, реакция][, участие]
        fixed = [10, 9, 9, None, None, 21, 17, 9] + ([11] if react else []) + ([8, 9] if team else [])
    free = 190 - 3 * len(fixed) - sum(w for w in fixed if w)
    name = round(free * 0.55)
    out, flex = list(fixed), [i for i, w in enumerate(fixed) if w is None]
    for n, i in enumerate(flex):   # первый гибкий столбец (фамилия) шире, последний добирает остаток
        out[i] = name if n == 0 else free - name if n == len(flex) - 1 else (free - name) // 2
    return out


def _prepare_results(block, points=None):
    """Итоговый протокол: записи по местам, ветер забега. Высота и шест — как в протоколах ЧРБ:
    компактная итоговая таблица и отдельная «По прыжкам» с сеткой высот колонками (O / X / -)."""
    entries_by_heat = {heat.pk: list(heat.entries.all()) for heat in block["heats"]}
    if block.get("group") == "jump_v":
        block["hj_cols"] = 0
        for heat in block["heats"]:
            items = entries_by_heat[heat.pk]
            heights = sorted({Decimal(h) for i in items for h in (i.attempts or {})})
            heat.hj_heights = [f"{h:.2f}" for h in heights]
            heat.hj_jump_off = any(i.jump_off for i in items)
            for item in items:
                cells = {Decimal(h): c for h, c in (item.attempts or {}).items()}
                item.hj_cells = [cells.get(h, "") for h in heights]
            block["hj_cols"] = max(block["hj_cols"], len(heights) + (1 if heat.hj_jump_off else 0))
        block["hj_colw"] = _hj_grid_widths(max(block["hj_cols"], 1))
    block["colw"] = _result_widths(block, block["event"].competition.team_scoring)
    for heat in block["heats"]:
        items = entries_by_heat[heat.pk]
        if block.get("group") == "jump_v":
            heat.hj_rows = sorted(items, key=lambda i: (i.position is None, i.position or 0))  # порядок жеребьёвки
        for item in items:
            value = (points or {}).get(item.pk)
            if isinstance(value, list):
                item.points = "-".join(_points_text(v) for v in value)
            else:
                item.points = f"{value:f}".rstrip("0").rstrip(".") if value else ""
        from .services.result_doc import order_key

        heat.sorted_entries = sorted(items, key=order_key)
        heat.wind_value = next((i.wind for i in items if i.wind is not None), None)


TRACK_GROUPS = ("run", "hurdles", "steeple", "walk")


def _results_sections(b, points) -> None:
    """Итоговый протокол нового образца: сводная таблица (бег в несколько кругов или забегов), затем круги
    от финала к забегам; каждый забег той же формы, что финал."""
    from apps.live.services.board import qualifiers
    from apps.scoring.services import standings as team_standings

    from .services import result_doc as rd

    event = b["event"]
    competition = event.competition
    team = competition.team_scoring
    group = b["group"]
    heats = b["heats"]
    by_pk = {i.pk: i for h in heats for i in h.entries.all()}
    overall = []
    for o in team_standings.overall_items(event):
        item = by_pk.get(o.pk)
        if item is None:
            continue
        o.affiliation, o.points = item.affiliation, item.points
        if hasattr(item, "region_text"):
            o.region_text = item.region_text
        overall.append(o)
    overall.sort(key=rd.order_key)                        # без места: NM, DNF, DQ, DNS в конце
    b["overall"] = overall
    rounds = sorted({h.round for h in heats})
    marks = {r: qualifiers(event, r) for r in rounds if r != rounds[-1]} if rounds else {}
    winds = {h.pk: h.wind_value for h in heats}
    wind = b["wind_applies"]
    reaction = b["show_reaction"]
    summary = None
    track_like = group in TRACK_GROUPS or group == "relay"
    multi = len(rounds) > 1 or len(heats) > 1
    names = []
    if track_like and group != "relay" and multi:
        names = [(r, {Heat.Round.HEATS: "Забеги", Heat.Round.SEMI: "Полуфинал", Heat.Round.FINAL: "Финал"}[r])
                 for r in rounds]
        if len(rounds) == 1:
            names = [(rounds[0], "Результат")]
    # одна сетка колонок на все таблицы вида: разряд, участие и очки в одном месте у сводной, финала и забегов
    grid = rd.Grid(team=team, reaction=reaction, rounds=len(names), nr=rd.record_mark(event),
                   region=event.competition.school_teams)
    b["nr_mark"] = grid.nr
    if group == "relay" and multi:
        summary = rd.relay_summary(b, overall, grid=grid)
    elif names:
        by_round = {r: {i.entry_row_id: i for h in heats if h.round == r for i in h.entries.all()} for r in rounds}
        summary = rd.summary_table(b, overall, names, by_round, marks, winds, grid=grid, wind=wind)
    b["summary"] = summary
    if group == "combined" and _combined_sections(b, overall, grid):
        return
    sections = []
    single = len(heats) == 1
    shown = rd.attempts_shown([i for h in heats for i in h.entries.all()])
    for rnd in sorted(rounds, reverse=True):
        for heat in [h for h in heats if h.round == rnd]:
            items = heat.sorted_entries
            points = summary is None and rnd == rounds[-1]      # очки там, где итоговые места
            rmarks = marks.get(rnd, {})
            # полоски 1-2-3: только в финале; если есть сводная таблица и нет финала — только в ней
            medals = rnd == Heat.Round.FINAL if len(rounds) > 1 else (summary is None)
            if group == "relay":
                table = rd.relay_table(b, items, grid=grid, points=points, medals=medals)
            elif group in TRACK_GROUPS:
                table = rd.track_table(b, items, rmarks, grid=grid, points=points, medals=medals)
            elif group == "jump_v":
                table = rd.height_table(b, items, getattr(heat, "hj_heights", []), getattr(heat, "hj_jump_off", False),
                                        rmarks, grid=grid, points=points, medals=medals)
            elif group in ("jump_h", "throw"):
                table = rd.field_table(b, items, rmarks, grid=grid, shown=shown, points=points,
                                       wind=group == "jump_h" and not competition.is_indoor, medals=medals)
            else:
                table = rd.simple_table(b, items, grid=grid, points=points,
                                        head="Сумма" if group == "combined" else "Результат", medals=medals)
            if not points:                                  # в забегах колонка очков пустая: без заголовка
                for col in table.cols:
                    if col.head == "Очки":
                        col.head = ""
            title = "" if single else heat.label
            if not title and not single:
                title = advance.round_name(event, rnd)
            sections.append({"title": title, "heat": heat, "table": table,
                             "wind": rd.wind_text(heat.wind_value) if wind and heat.wind_value is not None else ""})
    b["sections"] = sections
    for s in sections:
        rd.box_attempts(s.get("table"))
    b["badge"] = rd.implement_badge(event)
    if competition.masters and group not in ("relay", "combined"):
        _masters_sections(b, overall)
    b["recs"] = rd.records_strip(event, b["records_box"])
    days = sorted({timezone.localtime(h.start_at).date() for h in heats if h.start_at})
    b["days"] = days


def _masters_sections(b, overall) -> None:
    """Чемпионат ветеранов: сверху итог по возрастным группам (коэффициент WMA, абсолютный результат, место
    в абсолюте), ниже забеги и попытки без мест — как в протоколах ЧРБ среди ветеранов 2026."""
    from .services import masters_doc

    competition = b["event"].competition
    b["summary"] = masters_doc.masters_table(b, overall, team=competition.team_scoring)
    b["badge"] = ""                                  # снаряд у каждой группы свой: пишется над группой
    for s in b["sections"]:
        table = s["table"]
        # разряды ЕСК, участие «к/л» и очки по местам к ветеранам не относятся: колонки остаются пустыми
        blank = [n for n, col in enumerate(table.cols) if col.head in ("Очки", "Уч.", "Разр.")]
        for n in blank:
            table.cols[n].head = ""
        for row in table.rows:
            cells = row.get("cells")
            if cells:
                cells[0] = {"v": "", "cls": "pl"}
                for n in blank:
                    if n < len(cells):
                        cells[n] = {"v": "", "cls": cells[n].get("cls", "")}
            row["cls"] = ""


def _combined_sections(b, overall, grid) -> bool:
    """Многоборье с результатами по видам: итоговая таблица с блоком на спортсмена, затем протокол каждого вида.
    False — видов нет (внесена только сумма), протокол как раньше."""
    from apps.scoring.services import combined as tables

    from .services import combined_parts as cp
    from .services import result_doc as rd

    event = b["event"]
    parts = cp.parts_by_item(overall)
    if not parts:
        return False
    indoor = event.competition.is_indoor
    codes = cp.program(event)
    n = max([len(codes)] + [i for by in parts.values() for i in by])
    codes = (codes + [""] * n)[:n]
    for i, code in enumerate(codes):
        if not code:
            codes[i] = next((p.code for by in parts.values() for k, p in by.items() if k == i + 1), "")
    names = cp.part_names(codes)
    wind_codes = {c for c in codes if cp.has_wind(c, indoor)}
    sections = [{"title": "", "heat": None, "wind": "",
                 "table": rd.combined_table(b, overall, codes, names, parts, grid=grid, indoor=indoor,
                                            wind_codes=wind_codes)}]
    # Протокол каждого вида (Вера Епимашко, 11.12.2026): дата и время начала вида; в длине ветер только у попыток; в беге с ветром — по забегам, ветер над забегом справа, как в обычных видах.
    from types import SimpleNamespace

    any_reaction = any(p.reaction is not None for by in parts.values() for p in by.values())
    for i, code in enumerate(codes, 1):
        if not any(i in by for by in parts.values()):
            continue
        title = f"{i}. {tables.PART_NAMES.get(code, names[i - 1])}"
        start = cp.part_start(event, i)
        head = SimpleNamespace(start_at=timezone.localtime(start)) if start else None
        here = [p for by in parts.values() for k, p in by.items() if k == i]
        reaction = cp.is_track(code) and any(p.reaction is not None for p in here)
        heats = sorted({p.heat for p in here if p.heat}) if cp.is_track(code) else []
        if code in wind_codes and cp.is_track(code):
            groups = heats if len(heats) > 1 else [None]
            for h in groups:
                rows_here = [p for p in here if h is None or p.heat == h]
                winds = {p.wind for p in rows_here if p.wind is not None and not p.status}
                one = rd.wind_text(next(iter(winds))) if len(winds) == 1 else ""
                sections.append({"title": f"{title} · забег {h}" if h else title, "heat": head, "wind": one,
                                 "table": rd.combined_part_table(b, overall, i, code, parts, wind=len(winds) > 1,
                                                                 wind_head=len(winds) > 1, wind_here=len(winds) > 1,
                                                                 reaction=any_reaction, reaction_head=reaction,
                                                                 only_heat=h)})
            continue
        sections.append({"title": title, "heat": head, "wind": "",
                         "table": rd.combined_part_table(b, overall, i, code, parts, wind=False,   # Дима 11.12.2026: в длине ветер только у попыток
                                                         wind_head=False, wind_here=code in wind_codes,
                                                         reaction=any_reaction, reaction_head=reaction)})
    b["sections"] = sections
    for s in sections:
        rd.box_attempts(s.get("table"))
    b["badge"] = rd.implement_badge(event)
    b["recs"] = rd.records_strip(event, b["records_box"])
    b["days"] = sorted({timezone.localtime(h.start_at).date() for h in b["heats"] if h.start_at})
    b["combined_note"] = True
    return True


def _image_uri(field) -> str:
    """Картинка для WeasyPrint: файл с диска, не зависит от публичных адресов."""
    if not field:
        return ""
    try:
        return Path(field.path).as_uri()
    except (ValueError, NotImplementedError):
        return ""


def _pdf_context(blocks, competition, kind, user):
    """Выпуск, логотипы и данные итогового протокола для каждого блока."""
    for b in blocks:
        b["doc"] = documents.issue(b["event"], kind, user)
        b["logo_uri"] = _image_uri(competition.protocol_logo)
        b["bfla_uri"] = _bfla_logo_uri()
        b["partners_uri"] = _image_uri(competition.partners_image)
    if kind == ProtocolIssue.Kind.RESULTS:
        points = {}
        if competition.team_scoring:
            from apps.scoring.services import standings as team_standings

            points = team_standings.points_by_item(competition)
        for b in blocks:
            _prepare_results(b, points)
            _results_sections(b, points)
    elif kind == ProtocolIssue.Kind.START:
        for b in blocks:
            _start_sections(b)
    elif kind == ProtocolIssue.Kind.TECH:
        for b in blocks:
            _tech_sections(b)


def _pdf_response(request, blocks, competition, filename, kind=ProtocolIssue.Kind.START, collection=False):
    from .services import result_doc

    _pdf_context(blocks, competition, kind, request.user)
    template = TEMPLATES[kind]
    if blocks and not collection and len({b["event"].pk for b in blocks}) == 1:
        filename = result_doc.event_file_name(competition, blocks[0]["doc"]["name"])
    context = {"competition": competition, "blocks": blocks, "pdf": True}
    try:
        if kind == ProtocolIssue.Kind.RESULTS:
            content = render_results(competition, blocks, request.build_absolute_uri("/"), collection=collection)
        elif kind == ProtocolIssue.Kind.START:
            content = render_start(competition, blocks, request.build_absolute_uri("/"), collection=collection)
        else:
            context.update(_results_page_context(competition, blocks, start=True))
            content = _render_blocks(template, context, request.build_absolute_uri("/"))
    except PdfUnavailable:
        # Без WeasyPrint (локально на Windows) отдаём ту же страницу для печати из браузера
        context["pdf"] = False
        if kind in (ProtocolIssue.Kind.START, ProtocolIssue.Kind.TECH):
            context.update(_results_page_context(competition, blocks, start=True))
        elif kind == ProtocolIssue.Kind.RESULTS:
            context.update(_results_page_context(competition, blocks))
        return render(request, template, context)
    return pdf_file_response(content, filename)


def pdf_file_response(content: bytes, filename: str) -> HttpResponse:
    """PDF скачивается сразу под именем документа (KARB26_AT-….RS1..v1.pdf)."""
    response = HttpResponse(content, content_type="application/pdf")
    response["Content-Disposition"] = f"attachment; filename*=UTF-8''{quote(filename)}"
    return response


def _results_page_context(competition, blocks, start: bool = False) -> dict:
    from .services import result_doc

    first = blocks[0] if blocks else {}
    s, e = competition.start_date, competition.end_date
    dates = (f"{s:%d.%m.%Y}" if s == e else f"{s:%d}–{e:%d.%m.%Y}" if (s.year, s.month) == (e.year, e.month)
             else f"{s:%d.%m}–{e:%d.%m.%Y}")
    legend = list(result_doc.START_LEGEND if start else result_doc.LEGEND)
    marks = sorted({b.get("nr_mark") or result_doc.record_mark(b["event"]) for b in blocks if b.get("event")},
                   key=lambda m: (m != "NR", m)) or ["NR"]
    legend += [(m, result_doc.record_legend(m)) for m in marks]
    if competition.meet_records_id:
        legend.append(("MR", result_doc.meet_record_label(competition).lower()))
    if HeatEntry.objects.filter(heat__event__competition=competition).exclude(card="").exists():
        legend += result_doc.CARD_LEGEND
    if competition.team_scoring:
        legend.append(("к / л / в/к", "командный зачёт / лично / вне конкурса"))
    return {"fonts": _fonts_css(), "legend": legend, "dates": dates, "code": result_doc.file_code(competition), "logo_uri": first.get("logo_uri", ""),
            "bfla_uri": first.get("bfla_uri") or _bfla_logo_uri(), "partners_uri": first.get("partners_uri", ""),
            "issued": first.get("doc", {}).get("issued", "")}


def render_results(competition, blocks, base_url, collection=False) -> bytes:
    """Итоговый протокол: каждый вид отдельно («Лист N из M» по виду); сборник — титул, техническая страница
    с содержанием, виды, список участников с тренерами."""
    from io import BytesIO

    from pypdf import PdfReader, PdfWriter

    from .services import result_doc

    template = TEMPLATES[ProtocolIssue.Kind.RESULTS]
    base = {"competition": competition, "pdf": True, **_results_page_context(competition, blocks)}
    parts = [render_pdf(template, {**base, "part": "event", "blocks": [b]}, base_url=base_url) for b in blocks]
    if not collection:
        if len(parts) == 1:
            return parts[0]
    else:
        people = result_doc.participants(blocks, competition)
        roster = render_pdf(template, {**base, "part": "roster", "teams": people, "doc_name": "AT-ENTRY"},
                            base_url=base_url) if people else None
        matrix = _team_matrix(competition)
        teams_pdf = render_pdf(template, {**base, "part": "teams", "matrix": matrix, "doc_name": "AT-TEAM"},
                               base_url=base_url) if matrix else None
        cover = render_pdf(template, {**base, "part": "cover", "blocks": blocks}, base_url=base_url)
        groups = _team_groups(competition)
        tech_ctx = {**base, "part": "tech", "stats": result_doc.tech_stats(blocks), "chiefs": _chiefs(competition),
                    "team_totals": [] if groups else _team_totals(competition), "team_groups": groups,
                    "doc_name": "AT-TECH"}
        school_lists = _school_lists(competition)
        schools_pdf = render_pdf(template, {**base, "part": "schools", **school_lists, "doc_name": "AT-CLUBS"},
                                 base_url=base_url) if school_lists else None
        tech_pages = 1
        for _ in range(2):          # содержание с номерами страниц: техническая страница может занять больше листа
            page, toc = 2 + tech_pages, []
            if schools_pdf:
                toc.append({"title": "Список команд и школ", "badge": "", "page": page})
                page += len(PdfReader(BytesIO(schools_pdf)).pages)
            for b, part in zip(blocks, parts):
                toc.append({"title": b["title"], "badge": b.get("badge", ""), "page": page})
                page += len(PdfReader(BytesIO(part)).pages)
            if teams_pdf:
                toc.append({"title": "Командные результаты", "badge": "", "page": page})
                page += len(PdfReader(BytesIO(teams_pdf)).pages)
            if roster:
                toc.append({"title": "Список участников с тренерами", "badge": "", "page": page})
            tech = render_pdf(template, {**tech_ctx, "toc": toc}, base_url=base_url)
            pages = len(PdfReader(BytesIO(tech)).pages)
            if pages == tech_pages:
                break
            tech_pages = pages
        parts = [cover, tech] + ([schools_pdf] if schools_pdf else []) + parts + ([teams_pdf] if teams_pdf else []) + ([roster] if roster else [])
    writer = PdfWriter()
    for part in parts:
        writer.append(BytesIO(part))
    if collection:
        _link_toc(writer, toc)
    _share_images(writer)
    _compress(writer)
    out = BytesIO()
    writer.write(out)
    return out.getvalue()


def _prior_cards(event, heats) -> dict:
    """Карточки, полученные спортсменом раньше на этих соревнованиях (TR7.1): в предыдущих кругах этого вида
    и в видах, которые начались раньше. В стартовом рядом с фамилией пишется «YC»."""
    rounds = {h.round for h in heats}
    first_round = min(rounds) if rounds else 0
    start = min((h.start_at for h in heats if h.start_at), default=None)
    out = {}
    cards = (HeatEntry.objects.filter(heat__event__competition_id=event.competition_id).exclude(card="")
             .select_related("heat__event").order_by("heat__start_at", "pk"))
    for c in cards:
        if c.heat.event_id == event.pk:
            if c.heat.round >= first_round:
                continue
        else:
            when = c.heat.start_at or c.heat.event.start_at
            if start is None or when is None or when >= start:
                continue
        out[c.athlete_id] = c.card
    return out


def _start_sections(b) -> None:
    """Стартовый протокол нового образца: на каждый забег (группу) таблица одной сетки колонок."""
    import re

    from .services import result_doc as rd

    event = b["event"]
    team = event.competition.team_scoring
    relay = event.discipline.group == "relay"
    heats = b["heats"]
    single = len(heats) == 1
    prior = _prior_cards(event, heats)
    sections = []
    for heat in heats:
        items = sorted(heat.entries.all(), key=lambda i: (i.position is None, i.position or 0))
        for item in items:
            item.prior_card = prior.get(item.athlete_id, "")
        table = rd.relay_start_table(b, items, team=team) if relay else rd.start_table(b, items, team=team)
        title = "" if single else (heat.label or f"Забег {heat.number}")
        sections.append({"title": title, "heat": heat, "table": table, "count": len(items)})
    b["sections"] = sections
    b["badge"] = rd.implement_badge(event)
    b["recs"] = rd.start_records(event, b["records_box"])
    b["days"] = sorted({timezone.localtime(h.start_at).date() for h in heats if h.start_at})
    b["start_at"] = min((h.start_at for h in heats if h.start_at), default=None)
    b["count"] = sum(s["count"] for s in sections)
    b["heats_text"] = (f"{len(heats)} {'группы' if b.get('is_field') else 'забега'}" if 1 < len(heats) < 5 else
                       f"{len(heats)} {'групп' if b.get('is_field') else 'забегов'}" if len(heats) >= 5 else "")
    if b.get("doc") and heats:                       # круг в имени документа: h — забеги, f — финал
        letter = "f" if all(h.round == Heat.Round.FINAL for h in heats) else "h"
        b["doc"] = {**b["doc"], "name": re.sub(r"^(AT-.+?-[MWX]-)[a-z](-)", rf"\g<1>{letter}\2", b["doc"]["name"])}


def _tech_sections(b) -> None:
    """Технический протокол нового образца: шапка как у стартового, на каждый забег (группу) бланк судей
    для записи от руки. Техника и высота — альбомный лист."""
    from django.utils.html import format_html

    from .services import result_doc as rd

    _start_sections(b)
    event = b["event"]
    prior = _prior_cards(event, b["heats"])
    tech = []
    for s in b["sections"]:
        items = sorted(s["heat"].entries.all(), key=lambda i: (i.position is None, i.position or 0))
        for item in items:
            name = rd.relay_team_name(item) if b["group"] == "relay" else item.athlete.full_name
            card = prior.get(item.athlete_id, "")
            item.tech_name = rd.name_with_card(name, card) if card else format_html("{}", name)
            # вне конкурса — отметка у фамилии, чтобы судьи не дали место (Дима 11.12.2026)
            row = item.entry_row
            item.tech_vk = bool(row and row.scoring_part() == row.Participation.OUT_OF_COMPETITION)
            if item.tech_vk:
                item.tech_name = format_html('{}<span class="vk">в/к</span>', item.tech_name)
        tech.append({"title": s["title"], "heat": s["heat"], "items": items,
                     "has_vk": any(getattr(i, "tech_vk", False) for i in items)})
    b["tech"] = tech
    if b["group"] == "jump_v":
        fixed = 8 + 9 + (11 if b["is_pole"] else 0) + 13 + 10 + 10 + 9 + 10
        n = max(len(b["height_cols"]), 1)
        name, team = 38, 28
        free = 277 - fixed - name - team
        cell = min(5.5, free / (3 * n))
        b["tw"] = {"name": round(name + free - 3 * n * cell, 1), "team": team, "cell": round(cell, 2)}
    elif b["is_field"]:
        wind = 10 if b["wind_field"] else 0
        name, team = 40, 28
        free = 277 - (8 + 9 + 16 + 9 + 16 + 10 + 10) - name - team
        att = min(20, free / 6 - wind)
        b["tw"] = {"name": round(name + free - 6 * (att + wind), 1), "team": team, "att": round(att, 1)}
    b["tech_roles"] = (["Старший судья", "Секретарь", "Судья", "Судья"] if b["is_field"] else
                       ["Рефери по бегу", "Старший судья", "Старший судья фотофиниша", "Секретарь"])


def render_start(competition, blocks, base_url, collection=False) -> bytes:
    """Стартовый протокол нового образца, как итоговый: каждый вид (круг) отдельно; сборник — титул,
    техническая страница с содержанием по дням, виды по расписанию, список участников с тренерами."""
    from io import BytesIO

    from pypdf import PdfReader, PdfWriter

    from .services import result_doc

    template = TEMPLATES[ProtocolIssue.Kind.START]
    if collection:                                   # сборник по расписанию: финал вида там, где он идёт
        blocks = sorted(blocks, key=lambda b: (b.get("start_at") is None, b.get("start_at") or 0, b["event"].pk))
    base = {"competition": competition, "pdf": True, **_results_page_context(competition, blocks, start=True)}
    parts = [render_pdf(template, {**base, "part": "event", "blocks": [b]}, base_url=base_url) for b in blocks]
    toc = []
    if not collection:
        if len(parts) == 1:
            return parts[0]
    else:
        people = result_doc.start_participants(blocks, competition)
        roster = render_pdf(template, {**base, "part": "roster", "teams": people, "doc_name": "AT-ENTRY"},
                            base_url=base_url) if people else None
        cover = render_pdf(template, {**base, "part": "cover", "blocks": blocks}, base_url=base_url)
        n_people = sum(len(t["rows"]) for t in people)
        stats = [("Участников", n_people), ("Команд", len(people)), ("Видов", len({b["event"].pk for b in blocks})),
                 ("Забегов и групп", sum(len(b["heats"]) for b in blocks))]
        tech_ctx = {**base, "part": "tech", "stats": stats, "chiefs": _chiefs(competition), "doc_name": "AT-TECH"}
        tech_pages = 1
        for _ in range(2):
            page, toc = 2 + tech_pages, []
            for b, part in zip(blocks, parts):
                day = timezone.localtime(b["start_at"]).date() if b.get("start_at") else None
                title = f'{b["title"]} · {b["round_name"]}' if b.get("round_name") else b["title"]
                toc.append({"title": title, "badge": b.get("badge", ""),
                            "time": timezone.localtime(b["start_at"]) if b.get("start_at") else None,
                            "day": day, "page": page})
                page += len(PdfReader(BytesIO(part)).pages)
            if roster:
                toc.append({"title": "Список участников с тренерами", "badge": "", "round": "", "time": None,
                            "day": None, "page": page})
            tech = render_pdf(template, {**tech_ctx, "toc": toc}, base_url=base_url)
            pages = len(PdfReader(BytesIO(tech)).pages)
            if pages == tech_pages:
                break
            tech_pages = pages
        parts = [cover, tech] + parts + ([roster] if roster else [])
    writer = PdfWriter()
    for part in parts:
        writer.append(BytesIO(part))
    if collection:
        _link_toc(writer, toc)
    _share_images(writer)
    _compress(writer)
    out = BytesIO()
    writer.write(out)
    return out.getvalue()


def _compress(writer) -> None:
    """Одинаковые объекты частей (картинки, шрифты) — один раз. pypdf 7: remove_duplicates/remove_unreferenced
    (старые remove_identicals/remove_orphans бросают DeprecationError — из-за этого сборник весил 8 МБ)."""
    try:
        writer.compress_identical_objects(remove_duplicates=True, remove_unreferenced=True)
    except Exception:  # noqa: BLE001  не критично: файл просто будет больше
        import logging

        logging.getLogger(__name__).warning("PDF: не удалось убрать одинаковые объекты", exc_info=True)


def _share_images(writer) -> None:
    """Части сборника рендерятся отдельно, и каждая несёт свою копию логотипов. Одинаковые картинки
    (с одинаковой маской прозрачности) заменяются ссылкой на первую; лишние копии уходят при сжатии."""
    import hashlib

    from pypdf.generic import NameObject

    def digest(obj) -> str:
        obj = obj.get_object()
        mask = obj.get("/SMask")
        return hashlib.sha1(obj._data + (mask.get_object()._data if mask is not None else b"")
                            + repr((obj.get("/Width"), obj.get("/Height"))).encode()).hexdigest()

    first = {}
    for page in writer.pages:
        resources = page.get("/Resources")
        xobjects = resources.get_object().get("/XObject") if resources is not None else None
        if xobjects is None:
            continue
        xobjects = xobjects.get_object()
        for name in list(xobjects.keys()):
            ref = xobjects.raw_get(name)
            obj = ref.get_object()
            if obj.get("/Subtype") != "/Image" or not hasattr(obj, "_data"):
                continue
            key = digest(obj)
            if key in first:
                xobjects[NameObject(name)] = first[key]
            else:
                first[key] = ref


TOC_LINK = "https://toc.invalid/"


def _link_toc(writer, toc) -> None:
    """Содержание сборника кликабельно: ссылки-заглушки из шаблона ведут на страницу вида внутри файла;
    плюс закладки PDF по видам. Части рендерятся отдельно, поэтому ссылки переписываются после склейки."""
    from pypdf.generic import ArrayObject, NameObject, NumberObject

    total = len(writer.pages)
    for page in writer.pages:
        for ref in page.get("/Annots") or []:
            annot = ref.get_object()
            action = annot.get("/A")
            uri = str(action.get_object().get("/URI", "")) if action else ""
            if not uri.startswith(TOC_LINK):
                continue
            try:
                target = int(uri[len(TOC_LINK):]) - 1
            except ValueError:
                continue
            if not 0 <= target < total:
                continue
            del annot[NameObject("/A")]
            annot[NameObject("/Dest")] = ArrayObject([writer.pages[target].indirect_reference, NameObject("/Fit")])
            annot[NameObject("/Border")] = ArrayObject([NumberObject(0)] * 3)
    for t in toc:
        if 0 < t["page"] <= total:
            writer.add_outline_item(t["title"], t["page"] - 1)


def _fonts_css() -> str:
    """PT Sans из static: WeasyPrint читает файлы с диска."""
    from django.contrib.staticfiles import finders

    out = []
    for weight, style, name in ((400, "normal", "Regular"), (700, "normal", "Bold"), (400, "italic", "Italic"),
                                (700, "italic", "BoldItalic")):
        path = finders.find(f"fonts/pt-sans/PTSans-{name}.ttf")
        if path:
            out.append(f"@font-face {{ font-family: 'PT Sans'; font-weight: {weight}; font-style: {style}; "
                       f"src: url('{Path(path).as_uri()}') format('truetype'); }}")
    # узкий PT Sans Narrow: длинные спортшколы и фамилии сжимаются, а не обрезаются
    for weight, name in ((400, "Regular"), (700, "Bold")):
        path = finders.find(f"fonts/pt-sans/PTSansNarrow-{name}.ttf")
        if path:
            out.append(f"@font-face {{ font-family: 'PT Sans Narrow'; font-weight: {weight}; "
                       f"src: url('{Path(path).as_uri()}') format('truetype'); }}")
    return "\n".join(out)


def _chiefs(competition) -> list[dict]:
    """ГСК для технической страницы: главный судья и главный секретарь из раздела «Судейство»."""
    rows = []
    try:
        from apps.judging.models import CompetitionJudging
        from apps.judging.services.staffing import chiefs

        cj = CompetitionJudging.objects.filter(competition=competition).first()
        found = chiefs(cj) if cj else {}
    except Exception:  # noqa: BLE001  судейство не заведено — строки для подписи остаются пустыми
        found = {}
    for role, title in (("chief_judge", "Главный судья"), ("chief_secretary", "Главный секретарь")):
        user = found.get(role)
        rows.append({"title": title, "name": (user.get_full_name() or user.get_username()) if user else ""})
    return rows


def _points_text(value) -> str:
    text = f"{value:f}"
    return text.rstrip("0").rstrip(".") if "." in text else text


def _team_matrix(competition, overall: dict | None = None) -> dict | None:
    """Лист «Командные результаты» сборника: команды × виды, очки каждого зачётного результата.
    overall: уже посчитанные итоговые протоколы видов (вкладка «Результаты»), чтобы не считать их заново."""
    if not competition.team_scoring:
        return None
    if competition.masters:
        from .services import masters_doc

        m = masters_doc.competition_standings(competition)
        return m if m["teams"] else None
    from apps.scoring.services import standings as team_standings

    try:
        m = team_standings.team_matrix(competition, official_only=True, overall=overall)
    except Exception:  # noqa: BLE001
        return None
    if not m["rows"]:
        return None
    cols = [{"name": e.discipline.short_name or e.discipline.name, "sex": {"M": "м", "F": "ж"}.get(e.sex, "")}
            for e in m["columns"]]
    rows = [{**r, "total": _points_text(r["total"]),
             "cells": [[_points_text(v) for v in c] for c in r["cells"]]} for r in m["rows"]]
    per = round((277 - 24 - 14 - 10 - 9) / max(len(cols), 1), 2)    # лист альбомный: все виды в одну таблицу
    return {"columns": cols, "rows": rows, "col_mm": per}


def _points_plain(value) -> str:
    text = f"{value:f}"
    return text.rstrip("0").rstrip(".") if "." in text else text


def _team_groups(competition) -> list[dict]:
    """Спартакиада ДЮСШ: командные результаты отдельно среди городских и районных школ (титул сборника)."""
    if not (competition.team_scoring and competition.school_teams):
        return []
    from apps.scoring.services import standings as team_standings

    try:
        totals, _ = team_standings.standings(competition, official_only=True)
        groups = team_standings.team_groups(competition, totals) or []
    except Exception:  # noqa: BLE001
        return []
    return [{"title": title, "rows": [{"place": t.rank, "team": t.team, "points": _points_plain(t.total)}
                                      for t in items]} for title, items in groups if items]


def _school_lists(competition) -> dict:
    """Спартакиада ДЮСШ: нумерация команд (номер, команда, полное название, область) и школы, выступающие лично."""
    if not competition.school_teams:
        return {}
    from apps.entries.models import EntryRow

    teams = sorted(competition.school_teams_by_school().values(), key=lambda t: (t.number or 999, t.pk))
    team_ids = {t.school_id for t in teams}
    personal = {}
    rows = EntryRow.entered(competition).select_related("school__region", "athlete__school__region")
    for row in rows:
        school = row.school_for(competition)
        if school is not None and school.pk not in team_ids:
            personal[school.pk] = school
    personal_rows = sorted(personal.values(), key=lambda x: (x.region.sort_order, x.region.name, x.name))
    if not teams and not personal_rows:
        return {}
    return {"school_teams": [{"number": t.number or "", "label": t.label, "full_name": t.school.full_name,
                              "region": t.school.region.name, "category": t.get_category_display()} for t in teams],
            "personal_schools": [{"name": x.name, "full_name": x.full_name, "region": x.region.name}
                                 for x in personal_rows]}


def _team_totals(competition) -> list[dict]:
    if not competition.team_scoring:
        return []
    if competition.masters:
        from .services import masters_doc

        return [{"place": t["place"], "team": t["team"], "points": t["total"]}
                for t in masters_doc.competition_standings(competition)["teams"]]
    from apps.scoring.services import standings as team_standings

    try:
        totals, _ = team_standings.standings(competition, official_only=True)
    except Exception:  # noqa: BLE001
        return []
    out = []
    for n, t in enumerate(totals, 1):
        out.append({"place": t.rank or n, "team": t.team, "points": f"{t.total:f}".rstrip("0").rstrip(".")
                    if "." in f"{t.total:f}" else f"{t.total:f}"})
    return [r for r in out if r["team"]]


def _render_blocks(template, context, base_url) -> bytes:
    """Каждый протокол рендерится отдельно, чтобы «Лист N из M» считался по протоколу; затем файлы склеиваются.
    Части и склейка берутся с диска, если такой же HTML уже собирали (services/pdf_store): WeasyPrint только
    для изменившихся видов."""
    from .services import pdf_store

    competition = context["competition"]
    blocks = context["blocks"]
    if len(blocks) <= 1:
        return pdf_store.cached(competition, template, context, base_url, render_pdf)[1]
    try:
        from io import BytesIO

        from pypdf import PdfWriter
    except ImportError:                                  # без pypdf один файл: нумерация сквозная
        return pdf_store.cached(competition, template, context, base_url, render_pdf)[1]
    parts = [pdf_store.cached(competition, template, {**context, "blocks": [block]}, base_url, render_pdf)
             for block in blocks]
    key = pdf_store.key_of("merged", *(k for k, _ in parts))
    cached = pdf_store.get(competition, key)
    if cached is not None:
        return cached
    writer = PdfWriter()
    for _, part in parts:
        writer.append(BytesIO(part))
    _share_images(writer)
    _compress(writer)
    out = BytesIO()
    writer.write(out)
    content = out.getvalue()
    pdf_store.put(competition, key, content)
    return content


def _bfla_logo_uri() -> str:
    from django.contrib.staticfiles import finders

    # PNG 1840×520 (≈550 dpi на титуле): векторный SVG WeasyPrint рисует заново на каждом листе (~170 КБ на лист),
    # а картинка встраивается один раз и повторяется ссылкой
    path = finders.find("img/logo-bfla-print.png") or finders.find("img/logo-bfla.svg")
    return Path(path).as_uri() if path else ""


def _round_blocks(event: CompetitionEvent) -> list[dict]:
    """Блоки протокола вида: один на каждый круг, если вид идёт в несколько кругов (стартовый протокол финала отдельный)."""
    block = _event_block(event)
    rounds_present = sorted({h.round for h in block["heats"]})
    if not event.multi_round or len(rounds_present) <= 1:
        return [block]
    blocks = []
    for n, round_number in enumerate(rounds_present):
        part = dict(block)
        part["heats"] = [h for h in block["heats"] if h.round == round_number]
        part["round_name"] = advance.round_name(event, round_number)
        part["advance_lines"] = block["advance_lines"] if n == 0 else []
        blocks.append(part)
    return blocks


def _events_for_pdf(competition, day, kind=None, official_only=False):
    events = (
        competition.events.select_related("discipline", "age_group")
        .filter(heats__isnull=False).distinct()
        .order_by("start_at", "lynx_number")
    )
    if official_only:
        events = events.filter(results_official_at__isnull=False)
    picked = [e for e in events if not day or (e.start_at and timezone.localtime(e.start_at).date().isoformat() == day)]
    if kind == ProtocolIssue.Kind.RESULTS:
        from .services.result_doc import event_order_key

        # итоговый: все круги вида в одном протоколе, виды в порядке сборника (бег … многоборье)
        return [_event_block(e) for e in sorted(picked, key=event_order_key)]
    return [b for e in picked for b in _round_blocks(e)]


def _event_pdf(request, event_id, kind):
    event = get_object_or_404(CompetitionEvent.objects.select_related("competition", "discipline", "age_group"),
                              pk=event_id)
    _organizer(request, event)
    if kind == ProtocolIssue.Kind.RESULTS:
        return _pdf_response(request, [_event_block(event)], event.competition, "", kind)
    blocks = _round_blocks(event)
    wanted = request.GET.get("round", "")
    if wanted.isdecimal():
        picked = [b for b in blocks if any(h.round == int(wanted) for h in b["heats"])]
        blocks = picked or blocks
    return _pdf_response(request, blocks, event.competition, f"{kind}_{event.lynx_number or event.pk}.pdf", kind)


def _competition_pdf(request, competition_id, kind):
    competition = get_object_or_404(Competition, pk=competition_id)
    _organizer(request, competition)
    day = request.GET.get("day")
    from .services.result_doc import collection_file_name

    return _pdf_response(request, _events_for_pdf(competition, day, kind), competition,
                         collection_file_name(competition, kind, day), kind,
                         collection=kind == ProtocolIssue.Kind.RESULTS)


@login_required
def event_pdf(request, event_id):
    return _event_pdf(request, event_id, ProtocolIssue.Kind.START)


@login_required
def competition_pdf(request, competition_id):
    return _competition_pdf(request, competition_id, ProtocolIssue.Kind.START)


@login_required
def event_results_pdf(request, event_id):
    return _event_pdf(request, event_id, ProtocolIssue.Kind.RESULTS)


@login_required
def competition_results_pdf(request, competition_id):
    return _competition_pdf(request, competition_id, ProtocolIssue.Kind.RESULTS)


@login_required
def event_tech_pdf(request, event_id):
    return _event_pdf(request, event_id, ProtocolIssue.Kind.TECH)


@login_required
def competition_tech_pdf(request, competition_id):
    return _competition_pdf(request, competition_id, ProtocolIssue.Kind.TECH)


@login_required
def event_results(request, event_id):
    """Секретарь вводит результаты вида: время и реакция, попытки с ветром или высоты, статусы."""
    event = get_object_or_404(CompetitionEvent.objects.select_related("competition", "discipline", "age_group"),
                              pk=event_id)
    _organizer(request, event)
    group = event.discipline.group
    heights = []
    from apps.protocols.services import approval

    if request.method == "POST" and approval.locked(event):
        messages.error(request, "Вид утверждён: правка закрыта. Если подан протест, нажмите «Пересмотр» в «Результатах».")
        return redirect("protocols:results", event_id=event.pk)
    if request.method == "POST":
        later = advance.later_rounds(event)
        before = _round_snapshot(event, later)
        conflicts: list = []
        heights = results_apply.read_post(event, request.POST, conflicts)
        results_apply.recompute_event(event)
        messages.success(request, "Результаты сохранены, места посчитаны.")
        if conflicts:
            names = ", ".join(i.athlete.full_name for i in conflicts[:8])
            messages.warning(request, "Не перезаписаны результаты, которые изменились, пока страница была открыта "
                                      f"(например, приняты из Lynx): {names}. Проверьте их и внесите правку заново.")
        if later and _round_snapshot(event, later) != before:
            messages.warning(request, "Изменились результаты круга, по которому уже сформирован следующий. Состав "
                                      "следующего круга сам не меняется: проверьте его или удалите круг и сформируйте заново.")
        url = reverse("protocols:results", args=[event.pk])
        return redirect(f"{url}?heights={'+'.join(heights)}" if heights else url)
    block = _event_block(event)
    if group == "jump_v":
        stored = {h for heat in block["heats"] for item in heat.entries.all() for h in (item.attempts or {})}
        stored |= set(results_apply.clean_heights(request.GET.get("heights", "").replace("+", " ")))
        stored |= set(results_apply.clean_heights(event.bar_heights))
        heights = sorted(stored, key=Decimal)
    for heat in block["heats"]:
        for item in heat.entries.all():
            item.false_start = results.is_false_start(item.reaction)
            item.seen = results_apply.fingerprint(item)
            if group == "jump_v":
                item.cells = [(h, (item.attempts or {}).get(h, "")) for h in heights]
            elif block["is_field"]:
                have = item.attempts or []
                item.slots = [(n, (have[n - 1] if n <= len(have) else {"m": "", "w": ""})) for n in range(1, 7)]
        heat.wind_value = next((i.wind for i in heat.entries.all() if i.wind is not None), None)
        heat.hand = any(i.manual for i in heat.entries.all())
    from apps.lynx.models import LiveAttempt

    live_pending = 0
    if event.lynx_number:
        from apps.lynx.services.ingest import _live_filter

        live_pending = _live_filter(event.competition, event.lynx_number).filter(approved_at__isnull=True).count()
    options = advance.next_round_options(event)
    if options:
        last = advance.last_round(event)
        in_last = [h for h in block["heats"] if h.round == last]
        by_place, by_time = advance.default_advance(len(in_last), block["lanes"])
        tiers = advance.rules(event)
        block["rules_ready"] = bool(tiers)
        if tiers:
            by_place, by_time = tiers[0]["place"], tiers[0]["time"]
        if group in advance.TECH:
            by_place, by_time = advance.FINAL_SIZE_FIELD, 0
        block["advance"] = {"options": options, "by_place": by_place, "by_time": by_time,
                            "count": len(in_last), "field": group in advance.TECH}
    block.setdefault("rules_ready", False)
    block["later_rounds"] = advance.later_rounds(event)
    block["top8"] = results_apply.top_eight(event, block["heats"])
    if group == "jump_v":
        everyone = [i for h in block["heats"] for i in h.entries.all()]
        # колонка перепрыжки нужна, когда первое место делят или перепрыжка уже введена
        block["jump_off"] = (sum(1 for i in everyone if i.place == 1) > 1 or any(i.jump_off for i in everyone))
    block.update({"competition": event.competition, "heights": heights, "group": group, "live_pending": live_pending,
                  "locked": approval.locked(event), "in_review": approval.in_review(event),
                  "statuses": HeatEntry.Status.choices[1:], "cards": HeatEntry.Card.choices[1:]})
    return render(request, "protocols/event_results.html", block)


def _round_snapshot(event, later: list[int]) -> list:
    """Результаты и места кругов до последнего: по ним сформирован следующий круг."""
    if not later:
        return []
    return list(HeatEntry.objects.filter(heat__event=event, heat__round__lt=later[-1]).order_by("pk")
                .values_list("pk", "result_value", "status", "place"))


@login_required
@require_POST
def drop_round(request, event_id):
    """Секретарь удаляет последний сформированный круг без результатов, чтобы сформировать его заново."""
    event = get_object_or_404(CompetitionEvent, pk=event_id)
    _organizer(request, event)
    error = advance.drop_last_round(event)
    if error:
        messages.error(request, error + ".")
    else:
        messages.success(request, "Последний круг удалён, утверждение вида снято. Сформируйте круг заново "
                                  "или утвердите результаты: по правилам выхода он сформируется сам.")
    return redirect("protocols:results", event_id=event.pk)


@login_required
@require_POST
def upload_lif(request, competition_id):
    """Результаты из файлов .lif FinishLynx: несколько файлов за раз."""
    competition = get_object_or_404(Competition, pk=competition_id)
    _organizer(request, competition)
    files = request.FILES.getlist("files")
    if not files:
        messages.error(request, "Выберите файлы .lif или .rif.")
    from apps.accounts.uploads import MAX_LYNX, MB

    for f in files:
        if f.size > MAX_LYNX:
            messages.error(request, f"{f.name}: файл больше {MAX_LYNX // MB} МБ, пропущен.")
            continue
        if f.name.lower().endswith(".rif"):                     # реакции ReacTime
            from apps.lynx.services.rif import apply_rif

            rif = apply_rif(competition, f.name, f.read())
            text = f"{f.name}: реакций загружено {rif.applied}"
            if rif.false_starts:
                text += f", фальстартов {rif.false_starts}"
            text += "."
            if rif.errors:
                messages.warning(request, text + " " + "; ".join(rif.errors[:6]))
            else:
                messages.success(request, text)
            continue
        report = apply_lif(competition, f.name, f.read())
        if report.skipped:
            messages.info(request, f"{f.name}: нулевая проверка или пустой файл, пропущен.")
        elif report.errors:
            messages.warning(request, f"{f.name}: загружено {report.applied}. " + "; ".join(report.errors[:6]))
        else:
            messages.success(request, f"{f.name}: загружено результатов {report.applied}.")
    return redirect("protocols:start", competition_id=competition.pk)


# ─── итоговые протоколы для публики ──────────────────────────────────────────────────────────────────────

def _published_file_response(row, request=None):
    """Файл с диска потоком: базу почти не трогает (одна строка), память не забивает.
    ?view=1 — открыть в браузере (значок «глаз» на вкладке «Результаты»), иначе скачать."""
    from django.http import FileResponse

    inline = request is not None and request.GET.get("view") == "1"
    return FileResponse(row.file.open("rb"), as_attachment=not inline, filename=row.name,
                        content_type="application/pdf")


def public_event_protocol(request, competition_id, event_id):
    """Готовый PDF утверждённого вида: файл собран в фоне при утверждении, здесь только отдаётся с диска."""
    from .models import PublishedProtocol

    row = get_object_or_404(PublishedProtocol, competition_id=competition_id, event_id=event_id, kind="RS",
                            competition__published=True, event__results_official_at__isnull=False)
    if not row.file:
        raise Http404("Протокол ещё готовится")
    return _published_file_response(row, request)


def public_collection(request, competition_id):
    from .models import PublishedProtocol

    row = get_object_or_404(PublishedProtocol, competition_id=competition_id, event__isnull=True, kind="RS",
                            competition__published=True)
    if not row.file:
        raise Http404("Протокол ещё готовится")
    return _published_file_response(row, request)


def public_event_start(request, competition_id, event_id):
    """Стартовый вида для публики: если состав поменялся после сборки, файл пересобирается тут же (один вид — секунды)."""
    from .services import published

    # prefetch: сверка свежести (start_hash) читает все забеги и участников вида; без него запрос на каждого
    event = get_object_or_404(CompetitionEvent.objects.select_related("competition", "discipline", "age_group")
                              .prefetch_related("heats__entries__entry_row"),
                              pk=event_id, competition_id=competition_id, competition__published=True,
                              competition__start_published_at__isnull=False)
    if not event.heats.all():
        raise Http404("Старт вида ещё не сформирован")
    try:
        row = published.start_protocol(event)
    except PdfUnavailable:
        raise Http404("PDF недоступен")
    return _published_file_response(row, request)


def public_start_collection(request, competition_id):
    """Сборник стартовых: отдаётся готовый файл, устаревший пересобирается в фоне.

    Свежесть проверяет фоновый сборщик (сверка по всем видам, забегам и участникам стоила 2,5–3,5 с на каждое
    скачивание), и не чаще раза в минуту на соревнование. Планировщик и так пересобирает раз в 10 минут."""
    from django.core.cache import cache

    from .models import PublishedProtocol
    from .services import published

    row = get_object_or_404(PublishedProtocol, competition_id=competition_id, event__isnull=True, kind="SL",
                            competition__published=True, competition__start_published_at__isnull=False)
    if not row.file:
        raise Http404("Протокол ещё готовится")
    if cache.add(f"sl-check:{competition_id}", 1, 60):
        published.schedule(competition_id)
    return _published_file_response(row, request)


@login_required
def combined_results(request, event_id):
    """Многоборье по видам: секретарь вносит результат каждого вида (или берёт из Lynx), портал считает очки
    по таблицам WA, сумму и место после каждого вида. Сумма и итоговое место — в записи вида многоборья."""
    from apps.scoring.services import combined as tables

    from .services import combined_parts as cp

    event = get_object_or_404(CompetitionEvent.objects.select_related("competition", "discipline", "age_group"),
                              pk=event_id, discipline__group="combined")
    _organizer(request, event)
    competition = event.competition
    url = reverse("protocols:combined", args=[event.pk])
    if request.method == "POST" and request.POST.get("action") == "settings":
        text = request.POST.get("program", "").strip()
        try:
            codes = tables.parse_program(text)
        except ValueError as exc:
            messages.error(request, str(exc))
            return redirect(url)
        bad = [c for c in codes if not tables.has_table(event.sex, c)]
        if bad:
            messages.warning(request, "Нет таблицы очков WA для: " + ", ".join(cp.part_names(bad)) + " (очки будут 0).")
        event.combined_program = ", ".join(codes)
        raw = request.POST.get("lynx_from", "").strip()
        event.combined_lynx_from = int(raw) if raw.isdigit() else None
        event.save(update_fields=["combined_program", "combined_lynx_from"])
        messages.success(request, "Программа многоборья сохранена.")
        return redirect(url)
    codes = cp.program(event)
    try:
        index = int(request.GET.get("part") or request.POST.get("part") or 1)
    except ValueError:
        index = 1
    index = min(max(index, 1), max(len(codes), 1))
    if request.method == "POST" and codes:
        if request.POST.get("action") == "lynx":
            res = cp.import_lynx(event, index)
            if res.get("error"):
                messages.error(request, "Lynx: " + res["error"])
            else:
                messages.success(request, f"Из Lynx внесено: {res['applied']}.")
            if res.get("unmatched"):
                messages.warning(request, "Номеров нет в многоборье: " + ", ".join(str(b) for b in res["unmatched"]))
            return redirect(f"{url}?part={index}")
        code = codes[index - 1]
        manual = bool(request.POST.get("manual")) and cp.is_track(code)
        wind_all = cp.parse_wind(request.POST.get("wind", ""))
        rows, errors = {}, []
        for item in cp.items_of(event):
            key = f"r-{item.pk}"
            if key not in request.POST:
                continue
            try:
                status, value = cp.parse_input(code, request.POST.get(key, ""))
            except ValueError:
                errors.append(f"{item.athlete.full_name}: «{request.POST.get(key)}»")
                continue
            wind = cp.parse_wind(request.POST.get(f"w-{item.pk}", "")) if request.POST.get(f"w-{item.pk}", "").strip() \
                else wind_all
            rows[item.pk] = {"status": status, "result_value": value, "manual": manual,
                             "wind": wind if cp.has_wind(code, competition.is_indoor) else None,
                             "status_note": request.POST.get(f"n-{item.pk}", "").strip()[:60]}
        if "start" in request.POST:
            day = timezone.localtime(event.start_at).date() if event.start_at else None
            times = list(event.combined_times or [])
            times += [""] * (len(codes) - len(times))
            times[index - 1] = cp.parse_times([request.POST.get("start", "")], day)[0]
            event.combined_times = times[:len(codes)]
            event.save(update_fields=["combined_times"])
        cp.save_part(event, index, rows)
        if errors:
            messages.warning(request, "Не понял результат: " + "; ".join(errors))
        messages.success(request, f"{cp.SHORT.get(code, code)}: сохранено, очки и суммы пересчитаны.")
        nxt = request.POST.get("next")
        return redirect(f"{url}?part={index + 1 if nxt and index < len(codes) else index}")
    items = sorted(cp.items_of(event), key=lambda i: (i.place is None, i.place or 0, i.entry_row.bib or 0))
    parts = cp.parts_by_item(items)
    code = codes[index - 1] if codes else ""
    rows = []
    for item in items:
        by = parts.get(item.pk, {})
        current = by.get(index)
        rows.append({"item": item, "part": current,
                     "value": (current.result if current and current.status else
                               (current.result if current else "")),
                     "cells": [by.get(i) for i in range(1, len(codes) + 1)]})
    title, _ = event_titles(event)
    current_parts = [r["part"] for r in rows if r["part"]]
    return render(request, "protocols/combined_results.html", {
        "event": event, "competition": competition, "title": title, "codes": codes, "names": cp.part_names(codes),
        "tabs": list(enumerate(cp.part_names(codes), 1)), "index": index, "code": code, "rows": rows,
        "is_track": cp.is_track(code) if code else False, "wind": cp.has_wind(code, competition.is_indoor) if code else False,
        "manual": any(p.manual for p in current_parts), "no_table": [n for c, n in zip(codes, cp.part_names(codes))
                                                                    if not tables.has_table(event.sex, c)],
        "program_text": event.combined_program or ", ".join(codes),
        "lynx_number": event.combined_lynx_from + index - 1 if event.combined_lynx_from and code else None,
        "part_start": cp.part_start(event, index) if code else None,
    })


def _wind_event(event) -> bool:
    """Ветер меряют: бег до 200 м и барьеры до 110 м, длина, тройной."""
    d = event.discipline
    if d.code.removesuffix("-sh") in ("long-jump", "triple-jump"):
        return True
    return d.group in ("run", "hurdles") and bool(d.distance_m) and d.distance_m <= 200


@login_required
def judge_forms_pdf(request, competition_id):
    """Судейские бланки: формы соответствия электронных измерений, листы проверки снарядов, чек-листы ТД и рефери.
    ?event=<id> — бланки одного вида, ?kind=edm — один бланк. У каждого бланка своё имя (AT-LJ-M-f---.EDM)."""
    from .services import judge_forms as jf

    competition = get_object_or_404(Competition, pk=competition_id)
    _organizer(request, competition)
    one, day, kind = request.GET.get("event", ""), request.GET.get("day", ""), request.GET.get("kind", "")
    events, context = _judge_forms_context(competition, one, day, kind)
    from .services.result_doc import file_code

    doc = jf.file_doc(context["forms"], events[0] if one and events else None)
    if day and not one and doc == "AT-ALL.FORMS":
        doc = f"AT-ALL.FORMS-{day}"
    name = f"{file_code(competition)}_{doc}.pdf"
    template = "protocols/judge_forms_pdf.html"
    try:
        content = _judge_forms_file(competition, template, context, request.build_absolute_uri("/"))
    except PdfUnavailable:
        context["pdf"] = False
        return render(request, template, context)
    return pdf_file_response(content, name)


def _judge_forms_context(competition, one: str = "", day: str = "", kind: str = ""):
    """Состав бланков и контекст шаблона: для запроса и для заготовки в фоне. one — id вида, day — дата."""
    from apps.athletes.services.records import event_kg

    from django.utils.safestring import mark_safe

    from .services import judge_forms as jf
    from .services import result_doc as rd

    events = list(competition.events.select_related("discipline", "age_group", "competition")
                  .order_by("start_at", "lynx_number", "pk"))
    if one.isdecimal():
        events = [e for e in events if e.pk == int(one)]
    if day:
        events = [e for e in events if e.start_at and timezone.localtime(e.start_at).date().isoformat() == day]

    def head(event, kind):
        kg = event_kg(event)
        return {"kind": kind, "event": event, "doc": jf.form_doc(event, kind), "title": event_titles(event)[0], "badge": rd.implement_badge(event),
                "start": timezone.localtime(event.start_at) if event.start_at else None,
                "sex": {"M": "Муж", "F": "Жен"}.get(event.sex, "Смешанный"),
                "kg": rd._kg_text(kg) if kg else ""}

    forms = []
    implements = {e.pk for e in jf.implement_events(events)}
    personal = {e.pk for e in jf.personal_events(events)}
    edm = {e.pk for e in jf.edm_events(events)}
    sector = {e.pk for e in jf.sector_events(events)}
    indoor = competition.is_indoor
    for event in events:
        if event.pk in sector:
            forms.append({**head(event, "sector"), "sections": jf.sector_checklist(event, indoor)})
        if event.pk in personal:
            forms.append({**head(event, "personal"), "rows": range(1, jf.PERSONAL_ROWS + 1),
                          "pole": event.discipline.code in jf.VERTICAL})
        if event.pk in implements:
            forms.append({**head(event, "implements"), "columns": jf.implement_columns(event),
                          "rows": range(1, jf.IMPLEMENT_ROWS + 1)})
        if event.pk in edm:
            forms.append(head(event, "edm"))
        if kind == "record" and one:
            forms.append({**head(event, "record"), "rk": jf.record_kind(event),
                          "throw": event.discipline.group == "throw",
                          "wind": not competition.is_indoor and _wind_event(event),
                          "comp": competition})
        if event.discipline.is_relay:
            teams = jf.relay_teams(event)
            for i in range(0, len(teams), 2):
                forms.append({**head(event, "relay"), "teams": teams[i:i + 2],
                              "legs": range(1, event.discipline.relay_size + 1),
                              # строк вдвое больше этапов: вписать всех, кто может бежать (Дима 11.12.2026)
                              "rows": range(1, 2 * event.discipline.relay_size + 1)})
    if not one and not day:
        forms += [{"kind": k, "title": title, "doc": jf.form_doc(None, k), "rk": "", "wind": True, "comp": competition}
                  for k, title in jf.GENERIC_FORMS
                  if k != "pf_tie" or jf.running_events(events)]
        forms += [{"kind": "td", "title": "Технический делегат", "sections": jf.TD_CHECKLIST, "doc": jf.form_doc(None, "td")},
                  {"kind": "referee", "title": "Рефери", "sections": jf.REFEREE_CHECKLIST,
                   "doc": jf.form_doc(None, "referee")}]
    if kind:
        forms = [f for f in forms if f["kind"] == kind]
    if not forms:
        raise Http404("Таких бланков у соревнования нет")
    context = {"competition": competition, "forms": forms, "pdf": True, "edm_rule": jf.EDM_RULE,
               "edm_when": [("До начала вида", "от ожидаемого среднего результата", jf.EDM_POINTS),
                            ("После вида", "от лучшего результата вида", jf.EDM_POINTS_AFTER)],
               "edm_roles": jf.EDM_ROLES, "banned": jf.CALL_ROOM_BANNED,
               "banned_pics": [(t, mark_safe(i)) for t, i in zip(jf.CALL_ROOM_BANNED, jf.CALL_ROOM_ICONS)], "shoe_photos": jf.SHOE_PHOTOS,
               "implement_roles": ["Судья по снарядам", "Судья по снарядам", "Рефери"],
               **_results_page_context(competition, [], start=True)}
    now = timezone.localtime()
    context["issued"] = f"{now:%d.%m.%Y} в {now:%H:%M}"
    return events, context


def judge_forms_content(competition, day: str = "", base_url: str | None = None) -> tuple[str, bytes]:
    """Бланки соревнования (или дня) для заготовки в фоне: (имя файла, PDF)."""
    from .services import judge_forms as jf
    from .services.published import BASE_URL
    from .services.result_doc import file_code

    events, context = _judge_forms_context(competition, "", day, "")
    doc = jf.file_doc(context["forms"], None)
    if day and doc == "AT-ALL.FORMS":
        doc = f"AT-ALL.FORMS-{day}"
    return f"{file_code(competition)}_{doc}.pdf", _judge_forms_file(
        competition, "protocols/judge_forms_pdf.html", context, base_url or BASE_URL)


def tech_content(competition, day: str = "", base_url: str | None = None) -> bytes:
    """Технический протокол соревнования (или дня) для заготовки в фоне."""
    from .services.published import BASE_URL

    blocks = _events_for_pdf(competition, day or None, ProtocolIssue.Kind.TECH)
    if not blocks:
        return b""
    _pdf_context(blocks, competition, ProtocolIssue.Kind.TECH, None)
    context = {"competition": competition, "blocks": blocks, "pdf": True,
               **_results_page_context(competition, blocks, start=True)}
    return _render_blocks(TEMPLATES[ProtocolIssue.Kind.TECH], context, base_url or BASE_URL)


def _judge_forms_file(competition, template, context, base_url) -> bytes:
    """Бланки с диска, если состав бланков не менялся; время «сформировано» ключ не меняет."""
    from .services import pdf_store

    return pdf_store.cached(competition, template, context, base_url, render_pdf, volatile=(context["issued"],))[1]


def _touches_start(view):
    """После POST, меняющего старт (формирование, жеребьёвка, перестановки, круги), PDF стартовых пересобираются."""
    from functools import wraps

    @wraps(view)
    def wrapped(request, *args, **kwargs):
        response = view(request, *args, **kwargs)
        if request.method == "POST":
            competition_id = kwargs.get("competition_id")
            if competition_id is None and kwargs.get("event_id"):
                competition_id = CompetitionEvent.objects.filter(pk=kwargs["event_id"]).values_list(
                    "competition_id", flat=True).first()
            if competition_id:
                _start_changed(competition_id)
        return response
    return wrapped


build = _touches_start(build)
publish_start = _touches_start(publish_start)
redraw_event = _touches_start(redraw_event)
move_entries = _touches_start(move_entries)
set_joint = _touches_start(set_joint)
toggle_rounds = _touches_start(toggle_rounds)
set_heights = _touches_start(set_heights)
set_advance = _touches_start(set_advance)
build_by_rules = _touches_start(build_by_rules)
next_round = _touches_start(next_round)
drop_round = _touches_start(drop_round)
