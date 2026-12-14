from collections import defaultdict
from datetime import date

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Count, Q
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from apps.accounts.models import Organization
from apps.accounts.roles import can_manage, is_federation_admin, is_organizer, user_organization
from apps.competitions.models import Competition, CompetitionEvent

from .models import Entry, EntryRow
from .services import checks, entry_excel, notify
from .services import final as final_entry_service
from .services import validation as v
from .services.export import entry_rows_xlsx


# --- доступ -------------------------------------------------------------------


def _entry_for(request, pk) -> Entry:
    entry = get_object_or_404(Entry.objects.select_related("competition", "organization__region"), pk=pk)
    if user_organization(request.user) == entry.organization:
        return entry
    if not is_organizer(request.user):
        raise PermissionDenied("Это заявка другой организации")
    if not can_manage(request.user, entry):
        raise PermissionDenied("Это соревнование ведёт другой секретарь")
    return entry


SENT_STATUSES = (Entry.Status.SUBMITTED, Entry.Status.REVIEW, Entry.Status.ACCEPTED)


def _can_edit(request, entry: Entry) -> bool:
    """Предварительную заявку правят представитель команды (до дедлайна) и администратор федерации (всегда).
    Секретарь её не правит: у него окончательная заявка."""
    if is_federation_admin(request.user):
        return True
    if is_organizer(request.user):
        return False
    # Когда секретарь открыл окончательную заявку, команда её больше не меняет
    if entry.final_opened_at:
        return False
    # Отправленную заявку представитель не правит: её нужно отозвать, после этого править и отправить заново.
    # И отзывать, и править можно только пока идёт приём заявок
    if entry.status in SENT_STATUSES or entry.status == Entry.Status.REJECTED:
        return False
    if entry.status == Entry.Status.RETURNED and entry.competition.status() == "closed":
        # Секретарь вернул заявку на доработку: команда исправляет её и после дедлайна, до старта.
        # Новые виды после дедлайна проверка всё равно не пропустит, только правка уже заявленных
        return True
    return entry.competition.entries_open()


def _after_deadline(entry: Entry) -> bool:
    return timezone.now() > entry.competition.entries_deadline


# --- мои заявки ------------------------------------------------------------------


@login_required
def my_entries(request):
    organization = user_organization(request.user)
    entries = Entry.objects.none()
    if organization:
        entries = (
            Entry.objects.filter(organization=organization)
            .select_related("competition")
            .annotate(
                n_rows=Count("rows", filter=~Q(rows__status__in=["replaced", "removed"])),
                n_athletes=Count("rows__athlete", filter=~Q(rows__status__in=["replaced", "removed"]), distinct=True),
            )
            .order_by("-competition__start_date")
        )
    # Соревнование, которое уже прошло по датам, уходит в архив
    today = timezone.localdate()
    archive_qs = entries.filter(competition__end_date__lt=today)
    current_qs = entries.exclude(competition__end_date__lt=today)
    tab = "archive" if request.GET.get("tab") == "archive" else "current"
    return render(request, "entries/my_entries.html", {
        "entries": archive_qs if tab == "archive" else current_qs, "organization": organization, "tab": tab,
        "n_current": current_qs.count(), "n_archive": archive_qs.count()})


@login_required
def start_entry(request, competition_id):
    """Кнопка «Заявить»: открывает черновик организации или создаёт его."""
    competition = get_object_or_404(Competition, pk=competition_id)
    if competition.is_open_mode:
        messages.error(request, "Это соревнование без заявок: участников вносит секретарь.")
        return redirect("competitions:detail", pk=competition.pk)
    organization = user_organization(request.user)
    if can_manage(request.user, competition) and request.GET.get("org"):
        organization = get_object_or_404(Organization, pk=request.GET["org"])
    if organization is None:
        messages.error(request, "Ваш вход не привязан к организации. Обратитесь к администратору федерации.")
        return redirect("competitions:detail", pk=competition.pk)
    entry = Entry.objects.filter(competition=competition, organization=organization).first()
    if entry is None:
        if not competition.entries_open() and not is_federation_admin(request.user):
            messages.error(request, "Приём заявок закрыт.")
            return redirect("competitions:detail", pk=competition.pk)
        entry = Entry.objects.create(competition=competition, organization=organization)
    return redirect("entries:builder", pk=entry.pk)


# --- конструктор -------------------------------------------------------------------


def _rows_context(request, entry: Entry) -> dict:
    issues = checks.entry_issues(entry)
    if is_federation_admin(request.user):
        # Администратор правит заявку и после окончания приёма: срок и «только замены» ему не мешают
        issues = {k: [i for i in val if i.code not in ("deadline", "substitution")] for k, val in issues.items()}
    rows = list(
        # Замененные и снятые строки в заявке не показываются, они остаются только в базе
        entry.rows.exclude(status__in=[EntryRow.Status.REPLACED, EntryRow.Status.REMOVED])
        .exclude(event__discipline__group="relay")  # эстафеты составляются отдельно, на своей странице
        .select_related("athlete__region", "athlete__region2", "event__discipline", "event__age_group",
                                  "replaces__athlete")
        .prefetch_related("athlete__personalbests", "athlete__seasonbests")
        .order_by("event__discipline__sort_order", "event__age_group__category", "event_id", "id")
    )
    # Ошибки эстафет команда должна видеть: они блокируют отправку и приём заявки,
    # хотя сами строки эстафет в конструкторе не показываются
    relay_rows = list(entry.rows.exclude(status__in=[EntryRow.Status.REPLACED, EntryRow.Status.REMOVED])
                      .filter(event__discipline__group="relay")
                      .select_related("athlete", "event__discipline"))
    relay_issues, seen = [], set()
    for row in relay_rows:
        for i in issues.get(row.id, []):
            if (row.event_id, i.message) in seen:
                continue
            seen.add((row.event_id, i.message))
            relay_issues.append((row, i))
    year = entry.competition.start_date.year
    errors = sum(1 for _, i in relay_issues if i.level == v.ERROR)
    for row in rows:
        row.issues = issues.get(row.id, [])
        row.errors = [i for i in row.issues if i.level == v.ERROR]
        row.warnings = [i for i in row.issues if i.level == v.WARNING]
        errors += len(row.errors)
        row.allowed, _ = v.age_participations(row.athlete.birth_date, checks.age_group_info(row.event.age_group), year,
                                              entry.competition.team_scoring)
        row.aff = row.athlete.affiliation_for(entry.competition.affiliation_mode, entry.competition.start_date)
        row.spec = checks.event_spec(row.event)
        row.result_bad = any(i.code.startswith("result") for i in row.errors)
        row.pb = checks.athlete_pb(row.athlete, row.event, entry.competition.start_date.year)
        row.inactive = row.status in (EntryRow.Status.REPLACED, EntryRow.Status.REMOVED)

    active = [r for r in rows if not r.inactive]
    fill = defaultdict(int)
    for row in active:
        if row.participation == v.K and not row.event.discipline.is_relay:
            fill[row.event] += 1
    limits = [
        {"label": event.short_label, "n": n, "limit": event.team_limit or entry.competition.team_limit}
        for event, n in fill.items()
    ]
    for item in limits:
        item["full"] = item["n"] >= item["limit"]

    return {
        "entry": entry,
        "competition": entry.competition,
        "rows": rows,
        "relay_issues": relay_issues,
        "n_athletes": len({r.athlete_id for r in active}),
        "n_starts": len(active),
        "n_errors": errors,
        "n_unsent": sum(r.status == EntryRow.Status.DRAFT for r in active),
        "limits": limits,
        "can_edit": _can_edit(request, entry),
        "can_withdraw": entry.status in SENT_STATUSES and entry.competition.entries_open() and not entry.final_opened_at,
        "after_deadline": _after_deadline(entry),
        "is_organizer": is_organizer(request.user),
        "has_relays": any(e.discipline.is_relay for e in entry.competition.events.select_related("discipline")),
        "is_admin": is_federation_admin(request.user),
        "participations": [p for p in EntryRow.Participation.choices
                           if entry.competition.team_scoring or p[0] != EntryRow.Participation.TEAM],
    }


def _athletes_context(request, entry: Entry) -> dict:
    competition = entry.competition
    qs = checks.organization_athletes(entry.organization).select_related("region", "region2")
    q = request.GET.get("q", "").strip()
    sex = request.GET.get("sex", "")
    if q:
        # «Иванов Иван», «иванов и»: каждое слово ищется в фамилии или имени.
        # .title() нужен для SQLite: там icontains не сравнивает кириллицу без учёта регистра
        for word in q.split():
            qs = qs.filter(Q(last_name__icontains=word) | Q(first_name__icontains=word)
                           | Q(last_name__icontains=word.title()) | Q(first_name__icontains=word.title()))
    if sex in ("M", "F"):
        qs = qs.filter(sex=sex)
    groups = list(competition.age_groups.all())
    athletes = []
    for athlete in qs[:300]:
        fits = []
        for group in groups:
            allowed, _ = v.age_participations(athlete.birth_date, checks.age_group_info(group),
                                              competition.start_date.year, competition.team_scoring)
            if allowed:
                fits.append(group)
        athlete.fits = fits
        athletes.append(athlete)
    athletes.sort(key=lambda a: (not a.fits, a.last_name, a.first_name))
    return {"entry": entry, "athletes": athletes, "q": q, "sex": sex}


@login_required
def builder(request, pk):
    entry = _entry_for(request, pk)
    context = _rows_context(request, entry)
    context.update(_athletes_context(request, entry))
    return render(request, "entries/builder.html", context)


@login_required
def athlete_list(request, pk):
    entry = _entry_for(request, pk)
    return render(request, "entries/_athlete_list.html", _athletes_context(request, entry))


@login_required
def pick(request, pk, athlete_id):
    """Чипы дисциплин для спортсмена: что можно добавить и почему нельзя остальное."""
    entry = _entry_for(request, pk)
    athlete = get_object_or_404(checks.organization_athletes(entry.organization), pk=athlete_id)
    taken = set(entry.active_rows().filter(athlete=athlete).values_list("event_id", flat=True))
    options = [o for o in checks.athlete_events(athlete, entry.competition) if not o[0].discipline.is_relay]
    # Вне конкурса в младших группах показываем, только если своей группы в соревновании нет
    has_own_group = any(v.K in allowed for _, allowed, _ in options)
    chips = []
    for event, allowed, message in options:
        if has_own_group and allowed == {v.VK} and event.id not in taken:
            continue
        full = {v.K, v.L, v.VK} if entry.competition.team_scoring else {v.L, v.VK}
        chips.append({"event": event, "allowed": bool(allowed), "selected": event.id in taken,
                      "note": message if allowed and allowed != full else "",
                      "reason": message or "не подходит по возрасту"})
    chips.sort(key=lambda c: (not c["allowed"], c["event"].discipline.sort_order))
    return render(request, "entries/_pick.html", {"entry": entry, "athlete": athlete, "chips": chips,
                                                  "can_edit": _can_edit(request, entry)})


def _rows_response(request, entry):
    return render(request, "entries/_rows.html", _rows_context(request, entry))


@login_required
@require_POST
def add_row(request, pk):
    entry = _entry_for(request, pk)
    if not _can_edit(request, entry):
        raise PermissionDenied("Заявку сейчас нельзя менять")
    athlete = get_object_or_404(checks.organization_athletes(entry.organization), pk=request.POST.get("athlete"))
    event = get_object_or_404(CompetitionEvent, pk=request.POST.get("event"), competition=entry.competition)
    with transaction.atomic():
        # Двойной клик по чипу: второй запрос ждёт первый и видит уже созданную строку
        Entry.objects.select_for_update().filter(pk=entry.pk).first()
        _toggle_row(request, entry, athlete, event)
    response = _rows_response(request, entry)
    response["HX-Trigger"] = f"refresh-pick-{athlete.id}"
    return response


def _toggle_row(request, entry: Entry, athlete, event: CompetitionEvent):
    existing = entry.active_rows().filter(athlete=athlete, event=event).first()
    if existing:
        # Повторное нажатие на выбранный чип убирает вид
        _remove_row(entry, existing)
    else:
        allowed, _ = v.age_participations(athlete.birth_date, checks.age_group_info(event.age_group),
                                          entry.competition.start_date.year, entry.competition.team_scoring)
        if not checks.entry_can_team(entry):
            allowed = allowed - {EntryRow.Participation.TEAM}   # школа не из списка команд: только лично
        team_full = checks.team_counts(entry).get(event.id, 0) >= (event.team_limit or entry.competition.team_limit)
        # Заявочный: SB этого сезона, иначе прошлого; взятый из SB не правится
        sb = checks.season_best(athlete, event)
        by_organizer = _organizer_change(request, entry)
        EntryRow.objects.create(
            entry=entry, athlete=athlete, event=event,
            participation=checks.suggest_participation(allowed, team_full),
            seed_result=sb.result if sb else "",
            seed_value=sb.value if sb else None,
            seed_from_sb=bool(sb),
            # Дозаявку организатора команда не отправляет: строка сразу в заявке
            status=EntryRow.Status.PENDING if by_organizer else EntryRow.Status.DRAFT,
            added_after_submit=entry.was_submitted and not by_organizer,
        )


def _organizer_change(request, entry: Entry) -> bool:
    """Правка администратора в уже отправленной заявке: дозаявка и замены после приёма идут только через него."""
    return is_federation_admin(request.user) and entry.was_submitted


def _remove_row(entry: Entry, row: EntryRow):
    if entry.was_submitted and not row.added_after_submit:
        row.status = EntryRow.Status.REMOVED
        row.save(update_fields=["status"])
    else:
        row.delete()


@login_required
@require_POST
def update_row(request, pk, row_id):
    entry = _entry_for(request, pk)
    row = get_object_or_404(entry.rows.select_related("event__discipline", "event__age_group"), pk=row_id)
    if _can_edit(request, entry):
        if "seed_result" in request.POST and not row.seed_from_sb:
            row.seed_result, row.seed_value = checks.normalize_seed(request.POST["seed_result"], row.event)
        part = request.POST.get("participation")
        if part in dict(EntryRow.Participation.choices):
            row.participation = part
        row.save()
    if "participation" not in request.POST:
        # Результат влияет только на свою строку: отдаём её и счётчики, а не всю таблицу
        context = _rows_context(request, entry)
        context["r"] = next((r for r in context["rows"] if r.pk == row.pk), None)
        if context["r"] is not None:
            return render(request, "entries/_row_update.html", context)
    return _rows_response(request, entry)


@login_required
@require_POST
def delete_row(request, pk, row_id):
    entry = _entry_for(request, pk)
    row = get_object_or_404(entry.rows, pk=row_id)
    if _can_edit(request, entry):
        _remove_row(entry, row)
    response = _rows_response(request, entry)
    response["HX-Trigger"] = f"refresh-pick-{row.athlete_id}"
    return response


@login_required
@require_POST
def replace_row(request, pk, row_id):
    """Замена после дедлайна (только организатор): другой спортсмен в том же виде с тем же участием."""
    if not is_federation_admin(request.user):
        raise PermissionDenied("После окончания приёма замены делает администратор федерации")
    entry = _entry_for(request, pk)
    if entry.final_at:
        raise PermissionDenied("Окончательная заявка уже сформирована: сначала откатите её на шаг назад")
    row = get_object_or_404(entry.active_rows(), pk=row_id)
    athlete = get_object_or_404(checks.organization_athletes(entry.organization), pk=request.POST.get("athlete"))
    if row.event.sex != "X" and athlete.sex != row.event.sex:
        raise PermissionDenied("Пол спортсмена не подходит для этого вида")
    sb = checks.season_best(athlete, row.event)
    with transaction.atomic():
        row.status = EntryRow.Status.REPLACED
        row.save(update_fields=["status"])
        # added_after_submit включает проверку «после дедлайна только замена в том же виде» (validation.py)
        EntryRow.objects.create(entry=entry, athlete=athlete, event=row.event, participation=row.participation,
                                status=EntryRow.Status.PENDING, replaces=row, added_after_submit=True,
                                seed_result=sb.result if sb else "", seed_value=sb.value if sb else None,
                                seed_from_sb=bool(sb))
    return _rows_response(request, entry)


@login_required
def replace_options(request, pk, row_id):
    if not is_federation_admin(request.user):
        raise PermissionDenied("После окончания приёма замены делает администратор федерации")
    entry = _entry_for(request, pk)
    row = get_object_or_404(entry.active_rows().select_related("event__age_group"), pk=row_id)
    athletes = checks.organization_athletes(entry.organization)
    if row.event.sex != "X":
        athletes = athletes.filter(sex=row.event.sex)
    athletes = athletes.exclude(
        entry_rows__entry=entry, entry_rows__event=row.event)
    return render(request, "entries/_replace.html", {"entry": entry, "row": row, "athletes": athletes})


# --- отправка ------------------------------------------------------------------------


@login_required
def confirm(request, pk):
    entry = _entry_for(request, pk)
    context = _rows_context(request, entry)
    active = [r for r in context["rows"] if not r.inactive]
    summary = defaultdict(list)
    for row in active:
        summary[row.event.short_label].append(row)
    context["summary"] = dict(summary)
    context["errors"] = [(r, e) for r in active for e in r.errors]
    context["warnings"] = [(r, w) for r in active for w in r.warnings]

    if request.method == "POST":
        if not active:
            messages.error(request, "Заявка пустая.")
        elif context["n_errors"]:
            messages.error(request, "В заявке есть ошибки, отправить нельзя.")
        elif not request.POST.get("agree"):
            messages.error(request, "Подтвердите, что данные проверены.")
        elif not _can_edit(request, entry):
            messages.error(request, "Приём заявок закрыт.")
        else:
            entry.status = Entry.Status.SUBMITTED
            entry.submitted_at = timezone.now()
            entry.submitted_by = request.user
            entry.save(update_fields=["status", "submitted_at", "submitted_by", "updated_at"])
            entry.rows.filter(status=EntryRow.Status.DRAFT).update(status=EntryRow.Status.PENDING)
            return redirect("entries:sent", pk=entry.pk)
    return render(request, "entries/confirm.html", context)


@login_required
def sent(request, pk):
    entry = _entry_for(request, pk)
    context = _rows_context(request, entry)
    return render(request, "entries/sent.html", context)


@login_required
@require_POST
def withdraw(request, pk):
    entry = _entry_for(request, pk)
    if entry.final_opened_at:
        # Заявка уже в окончательном формировании: отзыв молча убрал бы команду из старта
        messages.error(request, "Заявка уже в окончательном формировании: сначала откатите её на шаг назад.")
        return redirect("entries:builder", pk=entry.pk)
    if entry.competition.entries_open() or is_federation_admin(request.user):
        entry.status = Entry.Status.WITHDRAWN
        entry.save(update_fields=["status", "updated_at"])
        messages.success(request, "Заявка отозвана.")
    return redirect("entries:my")


@login_required
def export_entry(request, pk):
    entry = _entry_for(request, pk)
    # В Excel только отправленная заявка, без черновых, снятых и отклонённых строк
    content = entry_rows_xlsx(entry.rows.exclude(status__in=EntryRow.NOT_ENTERED), entry.competition.affiliation_mode)
    return _xlsx_response(content, f"zayavka_{entry.organization.name}.xlsx")


# --- организатор ------------------------------------------------------------------------


def _organizer_only(request, obj=None):
    if not is_organizer(request.user):
        raise PermissionDenied("Только для организатора")
    if obj is not None and not can_manage(request.user, obj):
        raise PermissionDenied("Это соревнование ведёт другой секретарь")


@login_required
def organizer(request, competition_id):
    competition = get_object_or_404(Competition, pk=competition_id)
    _organizer_only(request, competition)
    entries = list(
        competition.entries.select_related("organization").order_by("organization__name")
        .annotate(n_draft=Count("rows", filter=Q(rows__status=EntryRow.Status.DRAFT)))
    )
    for entry in entries:
        entry.issues = checks.entry_issues(entry)
        # Неотправленные строки команды организатор не видит: это ещё черновик
        entry.row_list = list(
            entry.rows.exclude(status__in=[EntryRow.Status.DRAFT, EntryRow.Status.REPLACED, EntryRow.Status.REMOVED])
            .exclude(event__discipline__group="relay")
            .select_related("athlete", "event__discipline", "event__age_group")
            .order_by("event__discipline__sort_order", "athlete__last_name")
        )
        for row in entry.row_list:
            row.issue_list = entry.issues.get(row.id, [])
        entry.n_active = len(entry.row_list)
        entry.n_unsent = entry.n_draft
        entry.final_blocked = competition.entries_open()  # идёт приём предварительных заявок
        # Стадия заявки для секретаря: решение по предварительной, формирование, готово
        if entry.final_at:
            entry.stage, entry.stage_label, entry.stage_css = "done", "Окончательная заявка сформирована", "running"
        elif entry.final_opened_at:
            entry.stage, entry.stage_label, entry.stage_css = "forming", "Идёт окончательное формирование", "warn"
        elif entry.status == Entry.Status.ACCEPTED:
            entry.stage, entry.stage_label, entry.stage_css = "accepted", entry.get_status_display(), "ok"
        else:
            css = {"rejected": "err", "returned": "warn", "withdrawn": "done", "draft": "done"}.get(entry.status, "running")
            entry.stage, entry.stage_label, entry.stage_css = "review", entry.get_status_display(), css
    open_entry = request.GET.get("open", "")
    return render(request, "entries/organizer.html", {
        "competition": competition, "entries": entries, "statuses": Entry.Status.choices,
        "open_entry": int(open_entry) if open_entry.isdecimal() else None,
        "foreign_total": competition.foreign_applications.count(),
        "foreign_pending": competition.foreign_applications.filter(status="pending").count(),
    })


@login_required
@require_POST
def organizer_entry(request, pk):
    entry = get_object_or_404(Entry, pk=pk)
    _organizer_only(request, entry)
    status = request.POST.get("status")
    url = reverse("entries:organizer", args=[entry.competition_id]) + f"#entry-{entry.pk}"
    if status in dict(Entry.Status.choices) and status != entry.status:
        if entry.status in (Entry.Status.DRAFT, Entry.Status.WITHDRAWN):
            messages.error(request, f"{entry.organization}: команда ещё не отправила заявку.")
            return redirect(url)
        if status == Entry.Status.ACCEPTED:
            issues = checks.entry_issues(entry)
            if checks.has_errors({k: [i for i in val if i.code != "deadline"] for k, val in issues.items()}):
                messages.error(request, f"{entry.organization}: в заявке есть ошибки проверки. "
                                        "Верните её на доработку или исправьте.")
                return redirect(url)
    if status in dict(Entry.Status.choices):
        changed = status != entry.status
        entry.status = status
        entry.comment = request.POST.get("comment", entry.comment)
        entry.save(update_fields=["status", "comment", "updated_at"])
        if status == Entry.Status.ACCEPTED:
            entry.rows.filter(status=EntryRow.Status.PENDING).update(status=EntryRow.Status.ACCEPTED)
        if changed:
            link = request.build_absolute_uri(reverse("entries:builder", args=[entry.pk]))
            if notify.send_status(entry, link):
                messages.success(request, f"{entry.organization}: представителю отправлено письмо.")
    return redirect(url)


@login_required
def organizer_export(request, competition_id):
    competition = get_object_or_404(Competition, pk=competition_id)
    _organizer_only(request, competition)
    if not competition.final_ready():
        messages.error(request, "Окончательную заявку можно скачать, когда сформированы окончательные заявки всех команд.")
        return redirect("entries:organizer", competition_id=competition.pk)
    rows = (
        EntryRow.entered(competition)
    )
    return _xlsx_response(entry_rows_xlsx(rows, competition.affiliation_mode), f"zayavki_{competition.pk}_{date.today():%Y%m%d}.xlsx")


def _xlsx_response(content: bytes, filename: str) -> HttpResponse:
    response = HttpResponse(content, content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    response["Content-Disposition"] = f"attachment; filename*=UTF-8''{_quote(filename)}"
    return response


def _quote(name: str) -> str:
    from urllib.parse import quote

    return quote(name)


# --- заявка через Excel -------------------------------------------------------------------


def _template_lists(entry: Entry):
    competition = entry.competition
    events = list(competition.events.select_related("discipline", "age_group").order_by(
        "discipline__sort_order", "sex", "age_group__category"))
    athletes = list(checks.organization_athletes(entry.organization).select_related("region", "region2", "school"))
    return events, athletes


@login_required
def entry_template(request, pk):
    entry = _entry_for(request, pk)
    events, athletes = _template_lists(entry)
    rows = [
        entry_excel.TemplateRow(
            athlete=entry_excel.athlete_label(r.athlete.last_name, r.athlete.first_name, r.athlete.birth_date),
            event=r.event.short_label,
            result=r.seed_result,
            participation=entry_excel.PARTICIPATION_LABELS[r.participation],
        )
        for r in entry.active_rows().select_related("athlete__region", "athlete__region2", "athlete__school",
                                                    "event__discipline", "event__age_group")
    ]
    content = entry_excel.build_template(
        title=f"{entry.competition.name}. Заявка: {entry.organization}",
        events={sex: [e.short_label for e in events if e.sex == sex] for sex in ("M", "F")},
        athletes=[(entry_excel.athlete_label(a.last_name, a.first_name, a.birth_date), a.sex) for a in athletes],
        rows=rows,
    )
    return _xlsx_response(content, f"shablon_zayavki_{entry.organization.name}.xlsx")


@login_required
@require_POST
def entry_upload(request, pk):
    """Загрузка заполненного шаблона: строки добавляются или обновляются, ошибки показываются списком."""
    entry = _entry_for(request, pk)
    if not _can_edit(request, entry):
        raise PermissionDenied("Заявку сейчас нельзя менять")
    upload = request.FILES.get("file")
    if not upload:
        messages.error(request, "Выберите файл.")
        return redirect("entries:builder", pk=entry.pk)
    if upload.size > entry_excel.MAX_UPLOAD_BYTES:
        messages.error(request, f"Файл больше {entry_excel.MAX_UPLOAD_BYTES // 1024 // 1024} МБ: это не шаблон заявки.")
        return redirect("entries:builder", pk=entry.pk)
    try:
        rows = entry_excel.read_upload(upload.read())
    except ValueError as exc:
        messages.error(request, str(exc))
        return redirect("entries:builder", pk=entry.pk)

    events, athletes = _template_lists(entry)
    by_event = {e.full_label: e for e in events}
    by_event.update({e.short_label: e for e in events})
    by_athlete = {entry_excel.athlete_label(a.last_name, a.first_name, a.birth_date): a for a in athletes}
    participation = {v: k for k, v in entry_excel.PARTICIPATION_LABELS.items()}
    problems, added, updated = [], 0, 0
    for row in rows:
        athlete, event = by_athlete.get(row.athlete), by_event.get(row.event)
        part = participation.get(row.participation.lower())
        errors = []
        if athlete is None:
            errors.append(f"спортсмена «{row.athlete}» нет в базе организации")
        if event is None:
            errors.append(f"вида «{row.event}» нет в программе")
        if part is None:
            errors.append("участие должно быть к, л или в/к")
        elif part == "k" and not entry.competition.team_scoring:
            errors.append("в этом соревновании нет командного зачёта, укажите л или в/к")
        if athlete and event and event.sex != "X" and athlete.sex != event.sex:
            errors.append("вид не для этого пола")
        if errors:
            problems.append(f"Строка {row.row_no}: " + "; ".join(errors))
            continue
        sb = checks.season_best(athlete, event)
        if sb:  # есть SB: заявочный берётся из него, значение из файла не используется
            seed, value = sb.result, sb.value
        else:
            seed, value = checks.normalize_seed(row.result, event)
        existing = entry.active_rows().filter(athlete=athlete, event=event).first()
        if existing:
            existing.seed_result, existing.seed_value, existing.participation = seed, value, part
            existing.seed_from_sb = bool(sb)
            existing.save(update_fields=["seed_result", "seed_value", "participation", "seed_from_sb"])
            updated += 1
        else:
            by_organizer = _organizer_change(request, entry)
            EntryRow.objects.create(entry=entry, athlete=athlete, event=event, participation=part, seed_result=seed,
                                    seed_value=value, seed_from_sb=bool(sb),
                                    status=EntryRow.Status.PENDING if by_organizer else EntryRow.Status.DRAFT,
                                    added_after_submit=entry.was_submitted and not by_organizer)
            added += 1
    messages.success(request, f"Из файла добавлено строк: {added}, обновлено: {updated}. Проверьте заявку ниже.")
    for line in problems:
        messages.error(request, line)
    return redirect("entries:builder", pk=entry.pk)


# --- окончательная заявка (секретарь) ---------------------------------------------------------


def _final_context(entry: Entry, sort: str = "event") -> dict:
    """sort: «event» (по виду, внутри вида по фамилии) или «name» (по фамилии, внутри спортсмена по виду)."""
    issues = checks.entry_issues(entry)
    event_order = ("event__discipline__sort_order", "event__sex", "event__age_group__category", "event_id")
    name_order = ("athlete__last_name", "athlete__first_name", "athlete_id")
    order = (*name_order, *event_order) if sort == "name" else (*event_order, *name_order)
    rows = list(entry.active_rows().exclude(event__discipline__group="relay")
                .select_related("athlete", "event__discipline", "event__age_group").order_by(*order))
    pool = list(final_entry_service.pool_athletes(entry))
    events = list(entry.competition.events.select_related("discipline", "age_group")
                  .order_by("discipline__sort_order", "sex", "age_group__category"))
    team = entry.competition.team_scoring
    for row in rows:
        row.issue_list = [i for i in issues.get(row.id, []) if i.code != "deadline"]
        row.errors = [i for i in row.issue_list if i.level == v.ERROR]
        row.pool = [a for a in pool if row.event.sex == "X" or a.sex == row.event.sex]
        row.events = [e for e in events if e.sex in (row.athlete.sex, "X")]
        row.parts = [(c, lbl) for c, lbl in EntryRow.Participation.choices if team or c != EntryRow.Participation.TEAM]
    fill = defaultdict(int)
    for row in rows:
        if row.participation == v.K and not row.event.discipline.is_relay:
            fill[row.event] += 1
    limits = [{"label": e.short_label, "n": n, "limit": e.team_limit or entry.competition.team_limit,
               "full": n >= (e.team_limit or entry.competition.team_limit)} for e, n in fill.items()]
    actions = list(entry.final_log or [])
    actors = ", ".join(dict.fromkeys(a["by"] for a in actions))
    return {"entry": entry, "competition": entry.competition, "rows": rows, "actions": actions, "sort": sort,
            "actors": actors, "limits": limits if team else [],
            "pool": pool, "all_events": events,
            "parts": [(c, lbl) for c, lbl in EntryRow.Participation.choices if team or c != EntryRow.Participation.TEAM],
            "n_errors": sum(1 for r in rows for i in r.issue_list if i.level == v.ERROR),
            "pool_count": len(pool)}


@login_required
def final_entry(request, pk):
    entry = get_object_or_404(Entry.objects.select_related("competition", "organization"), pk=pk)
    _organizer_only(request, entry)
    competition = entry.competition
    if request.method == "POST":
        action = request.POST.get("action")
        if action == "open" and not entry.was_submitted:
            messages.error(request, "Команда ещё не отправляла предварительную заявку.")
        elif action == "open" and entry.status in (Entry.Status.WITHDRAWN, Entry.Status.REJECTED):
            messages.error(request, "Заявка отозвана или отклонена: сначала верните её в работу.")
        elif action == "open" and competition.entries_open():
            messages.error(request, "Окончательную заявку можно формировать после окончания приёма предварительных заявок.")
        elif action == "open":
            final_entry_service.open_final(entry)
            messages.success(request, "Окончательная заявка открыта: меняйте спортсменов из предварительной заявки.")
        elif action == "reopen":
            if not is_federation_admin(request.user):
                raise PermissionDenied("Открыть сформированную заявку может только администратор")
            final_entry_service.reopen(entry)
            messages.success(request, "Окончательная заявка снова открыта для правок.")
        elif action == "rollback":
            if not is_federation_admin(request.user):
                raise PermissionDenied("Откатить заявку может только администратор")
            step = final_entry_service.rollback(entry, request.user)
            messages.success(request, f"Заявка откатана на шаг назад: {step}." if step else "Откатывать нечего.")
            return redirect(reverse("entries:organizer", args=[competition.pk]) + f"#entry-{entry.pk}")
        elif action == "finalize":
            error = final_entry_service.finalize(entry, request.user)
            if error:
                messages.error(request, error)
            else:
                messages.success(request, "Окончательная заявка сформирована.")
        elif action == "add" and entry.final_opened_at and not entry.final_at:
            athlete = final_entry_service.pool_athletes(entry).filter(pk=request.POST.get("athlete") or 0).first()
            event = competition.events.select_related("discipline", "age_group").filter(
                pk=request.POST.get("event") or 0).first()
            participation = request.POST.get("participation", EntryRow.Participation.PERSONAL)
            error = final_entry_service.validate_change(entry, None, athlete, event, participation)
            if error:
                messages.error(request, f"Добавить не удалось: {error}")
            else:
                new_row = final_entry_service.add_row(entry, athlete, event, participation)
                final_entry_service.log(entry, request.user, f"Добавлен: {final_entry_service.label(new_row)}")
                messages.success(request, "Спортсмен добавлен на дополнительный вид.")
        elif action == "save" and entry.final_opened_at and not entry.final_at:
            row = get_object_or_404(entry.active_rows().select_related("event__discipline", "event__age_group"),
                                    pk=request.POST.get("row"))
            decline = bool(request.POST.get("decline"))
            athlete = final_entry_service.pool_athletes(entry).filter(pk=request.POST.get("athlete") or 0).first()
            event = competition.events.select_related("discipline", "age_group").filter(
                pk=request.POST.get("event") or 0).first()
            participation = request.POST.get("participation", row.participation)
            error = None if decline else final_entry_service.validate_change(entry, row, athlete, event, participation)
            before = final_entry_service.label(row)
            old_seed = row.seed_result
            if error:
                messages.error(request, f"{row.athlete.full_name}: {error}")
            elif final_entry_service.apply_change(entry, row, athlete or row.athlete, event or row.event,
                                                  participation, decline):
                if decline:
                    final_entry_service.log(entry, request.user, f"Снят: {before}")
                else:
                    row.refresh_from_db()
                    final_entry_service.log(entry, request.user, f"Было: {before}. Стало: {final_entry_service.label(row)}")
                messages.success(request, "Спортсмен снят со старта." if decline else "Правка сохранена.")
            if not error and not decline and "seed_result" in request.POST:
                row.refresh_from_db()
                if final_entry_service.apply_seed(row, request.POST["seed_result"]):
                    final_entry_service.log(entry, request.user,
                                            f"{final_entry_service.label(row)}: заявочный {old_seed or '—'} → {row.seed_result or '—'}")
                    messages.success(request, "Заявочный результат сохранён.")
        url = reverse("entries:final", args=[entry.pk])
        return redirect(f"{url}?sort=name" if request.GET.get("sort") == "name" else url)  # сортировка сохраняется
    sort = "name" if request.GET.get("sort") == "name" else "event"
    context = _final_context(entry, sort) if entry.final_opened_at else {"entry": entry, "competition": competition}
    return render(request, "entries/final.html", context)


@login_required
def final_export(request, pk):
    entry = get_object_or_404(Entry.objects.select_related("competition", "organization"), pk=pk)
    _organizer_only(request, entry)
    rows = entry.rows.exclude(status__in=EntryRow.NOT_ENTERED)
    return _xlsx_response(entry_rows_xlsx(rows, entry.competition.affiliation_mode),
                          f"okonchatelnaya_{entry.organization.name}.xlsx")


@login_required
def final_pdf(request, pk, sort):
    """Окончательная заявка команды в PDF: по фамилии или по стартовому номеру. Доступна, когда она сформирована."""
    from pathlib import Path
    from urllib.parse import quote

    from apps.protocols.services.pdf import PdfUnavailable, render_pdf

    entry = _entry_for(request, pk)
    if not entry.final_at:
        raise PermissionDenied("Окончательная заявка ещё не сформирована")
    competition = entry.competition
    rows = list(entry.rows.exclude(status__in=EntryRow.NOT_ENTERED)
                .select_related("athlete__region", "athlete__region2", "event__discipline", "event__age_group"))
    for row in rows:
        row.aff = row.athlete.affiliation_for(competition.affiliation_mode, competition.start_date)
    order = {e: i for i, e in enumerate(sorted({r.event for r in rows},
                                                  key=lambda e: (e.discipline.sort_order, e.sex, e.age_group.category, e.pk)))}
    if sort == "bib":
        rows.sort(key=lambda r: (r.bib is None, r.bib or 0, order[r.event]))
    else:
        rows.sort(key=lambda r: (r.athlete.last_name.casefold(), r.athlete.first_name.casefold(), order[r.event]))

    def uri(field):
        try:
            return Path(field.path).as_uri() if field else ""
        except (ValueError, NotImplementedError):
            return ""

    suffix = "po_nomeru" if sort == "bib" else "po_familii"
    context = {
        "entry": entry, "competition": competition, "rows": rows, "sort": sort, "pdf": True,
        "n_athletes": len({r.athlete_id for r in rows}),
        "n_men": len({r.athlete_id for r in rows if r.athlete.sex == "M"}),
        "n_women": len({r.athlete_id for r in rows if r.athlete.sex == "F"}),
        "logo_uri": uri(competition.protocol_logo),
        "partners_uri": uri(competition.partners_image),
        "formed_by": (entry.final_by.get_full_name() or entry.final_by.get_username()) if entry.final_by else "",
        # название идёт в CSS-строку колонтитула: кавычки и обратные слэши убираем
        "doc_name": f"{competition.name} · {entry.organization} · окончательная заявка".replace('"', "'").replace("\\", "/"),
    }
    filename = f"final_{entry.organization.pk}_{suffix}.pdf"
    try:
        content = render_pdf("entries/final_pdf.html", context, base_url=request.build_absolute_uri("/"))
    except PdfUnavailable:
        context["pdf"] = False  # без WeasyPrint отдаём страницу для печати
        return render(request, "entries/final_pdf.html", context)
    response = HttpResponse(content, content_type="application/pdf")
    response["Content-Disposition"] = f"inline; filename*=UTF-8''{quote(filename)}"
    return response
