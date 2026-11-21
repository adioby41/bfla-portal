"""Правки спортсменов: представитель команды предлагает, администратор федерации принимает или отклоняет."""

from datetime import date

from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from apps.accounts.models import Region
from apps.accounts.roles import is_federation_admin, user_organization
from apps.entries.services.checks import organization_athletes

from .models import (Athlete, AthleteChangeRequest, AthleteDocument, Coach, DocumentSubmission,
                     NewAthleteRequest)
from .services import changes as change_service
from .services import guests as guest_service
from .services import coach_tools, submissions
from .services import merge as merge_service
from .services.documents import expires_soon


class ProposeForm(forms.ModelForm):
    comment = forms.CharField(label="Комментарий для федерации", required=False,
                              widget=forms.Textarea(attrs={"rows": 2}),
                              help_text="Например: «сменил школу с сентября» или «опечатка в фамилии»")

    class Meta:
        model = Athlete
        fields = AthleteChangeRequest.FIELDS
        widgets = {"birth_date": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d")}


def _own_athletes(request):
    organization = user_organization(request.user)
    if organization is None:
        raise PermissionDenied("Вход не привязан к организации")
    return organization, organization_athletes(organization)


@login_required
def my_athletes(request):
    organization, athletes = _own_athletes(request)
    q = request.GET.get("q", "").strip()
    athletes = athletes.select_related("region", "region2", "school").prefetch_related("documents")
    if q:
        athletes = athletes.filter(last_name__icontains=q) | athletes.filter(last_name__icontains=q.capitalize())
    today = date.today()
    rows = []
    for athlete in athletes.order_by("last_name", "first_name"):
        docs = list(athlete.documents.all())

        def until(kind):
            """До какой даты действует документ (самый поздний срок), None если действующего нет."""
            dates = [d.valid_until for d in docs if d.kind == kind and d.valid_on(today)]
            return max(dates) if dates else None

        license_until = until(AthleteDocument.Kind.LICENSE)
        nada_until = until(AthleteDocument.Kind.NADA)
        rows.append({
            "athlete": athlete, "license": license_until, "nada": nada_until,
            "license_soon": license_until is not None and expires_soon(license_until, today),
            "nada_soon": nada_until is not None and expires_soon(nada_until, today),
        })
    tab = request.GET.get("tab")
    tab = tab if tab in ("changes", "documents", "new") else "athletes"
    archive = request.GET.get("show") == "archive"            # ответ получен: архив вкладки
    pending, answered = AthleteChangeRequest.Status.PENDING, ("accepted", "rejected")
    requests_qs = AthleteChangeRequest.objects.filter(organization=organization)
    documents_qs = DocumentSubmission.objects.filter(organization=organization)
    new_qs = NewAthleteRequest.objects.filter(organization=organization)

    def pick(qs):
        return qs.exclude(status=pending) if archive else qs.filter(status=pending)

    requests_ = pick(requests_qs).select_related("athlete")[:100] if tab == "changes" else []
    documents = pick(documents_qs).select_related("athlete", "region2")[:100] if tab == "documents" else []
    new_requests = pick(new_qs).select_related("possible_duplicate", "created_athlete", "region")[:100] if tab == "new" else []
    counts = {
        "athletes": len(rows),
        "new_pending": new_qs.filter(status=pending).count(), "new_archive": new_qs.exclude(status=pending).count(),
        "changes_pending": requests_qs.filter(status=pending).count(),
        "changes_archive": requests_qs.exclude(status=pending).count(),
        "documents_pending": documents_qs.filter(status=pending).count(),
        "documents_archive": documents_qs.exclude(status=pending).count(),
    }
    return render(request, "athletes/my_athletes.html", {
        "organization": organization, "rows": rows, "q": q, "requests": requests_, "documents": documents, "new_requests": new_requests,
        "today": today, "tab": tab, "counts": counts, "archive": archive})


@login_required
def propose(request, pk):
    organization, athletes = _own_athletes(request)
    athlete = get_object_or_404(athletes, pk=pk)
    pending = athlete.change_requests.filter(status=AthleteChangeRequest.Status.PENDING).first()
    # Форма работает на копии: карточка меняется только после решения федерации
    form = ProposeForm(request.POST or None, instance=Athlete.objects.get(pk=athlete.pk))
    if request.method == "POST" and form.is_valid():
        changes = change_service.diff(athlete, form.cleaned_data)
        if not changes:
            messages.info(request, "Вы ничего не изменили.")
        else:
            AthleteChangeRequest.objects.create(athlete=athlete, organization=organization, proposed_by=request.user,
                                                changes=changes, comment=form.cleaned_data["comment"])
            messages.success(request, "Правка отправлена в федерацию. Карточка изменится после её решения.")
            return redirect(reverse("athletes:my") + "?tab=changes")
    return render(request, "athletes/propose.html", {"athlete": athlete, "form": form, "pending": pending})


def _federation(request):
    if not is_federation_admin(request.user):
        raise PermissionDenied("Только для администратора федерации")


@login_required
def review_list(request):
    """Раздел «Правки» для администратора федерации: вкладки «Спортсмены», «Документы», «Тренеры»."""
    _federation(request)
    tab = request.GET.get("tab")
    tab = tab if tab in ("documents", "coaches", "new", "online", "duplicates") else "athletes"
    context = {"tab": tab}
    if tab == "athletes":
        status = request.GET.get("status", AthleteChangeRequest.Status.PENDING)
        context.update(status=status, statuses=AthleteChangeRequest.Status.choices,
                       items=AthleteChangeRequest.objects.filter(status=status).select_related(
                           "athlete", "organization", "proposed_by", "reviewed_by")[:200])
    elif tab == "new":
        status = request.GET.get("status", NewAthleteRequest.Status.PENDING)
        context.update(status=status, statuses=NewAthleteRequest.Status.choices,
                       items=NewAthleteRequest.objects.filter(status=status).select_related(
                           "organization", "submitted_by", "reviewed_by", "region", "school",
                           "possible_duplicate__region", "created_athlete")[:200])
    elif tab == "documents":
        status = request.GET.get("status", DocumentSubmission.Status.PENDING)
        items = list(DocumentSubmission.objects.filter(status=status).select_related(
            "athlete__region", "athlete__region2", "organization", "submitted_by", "region2", "reviewed_by")[:200])
        for item in items:
            item.default_until = item.valid_until or submissions.default_valid_until(item.kind)
        context.update(status=status, statuses=DocumentSubmission.Status.choices, items=items)
    elif tab == "online":
        comp_id = int(request.GET["comp"]) if request.GET.get("comp", "").isdecimal() else None
        items = list(guest_service.queue(comp_id)[:100])
        context.update(comp_id=comp_id, comps=guest_service.competitions_in_queue(),
                       total=guest_service.queue(comp_id).count())
        for guest in items:
            guest.candidates = guest_service.candidates(guest)
            guest.teams = guest_service.teams(guest)
            guest.start_rows = list(guest_service.starts(guest)[:6])
        context["exact"] = sum(1 for g in items if guest_service.exact_match(g) is not None)
        context.update(items=items, regions=Region.objects.order_by("sort_order", "name"))
    elif tab == "duplicates":
        kind = request.GET.get("kind", "")
        kind = kind if kind in (merge_service.SURNAME, merge_service.TYPO) else None
        pairs = merge_service.candidate_pairs(kind, limit=100)
        for p in pairs:
            for a in (p.first, p.second):
                a.n_starts = a.entry_rows.count() + a.heat_entries.count()
                a.n_bests = a.personalbests.count()
            # основной профиль по умолчанию — тот, где больше данных
            p.keep = p.first if (p.first.n_starts, p.first.n_bests) >= (p.second.n_starts, p.second.n_bests) else p.second
        context.update(pairs=pairs, kind=kind or "", kinds=[merge_service.SURNAME, merge_service.TYPO])
    else:
        context["groups"] = coach_tools.duplicate_groups()
    context["counts"] = {
        "online": guest_service.queue().count(),
        "athletes": AthleteChangeRequest.objects.filter(status=AthleteChangeRequest.Status.PENDING).count(),
        "documents": DocumentSubmission.objects.filter(status=DocumentSubmission.Status.PENDING).count(),
        "new": NewAthleteRequest.objects.filter(status=NewAthleteRequest.Status.PENDING).count(),
    }
    return render(request, "athletes/review.html", context)


@login_required
@require_POST
def merge_athletes(request):
    """Дубли: объединить два профиля в один или отметить, что это разные люди."""
    _federation(request)
    ids = [int(x) for x in (request.POST.get("first", ""), request.POST.get("second", "")) if x.isdecimal()]
    found = {a.pk: a for a in Athlete.objects.filter(pk__in=ids)}
    back = reverse("athletes:review") + "?tab=duplicates" + (f"&kind={request.POST['kind']}" if request.POST.get("kind") else "")
    if len(found) != 2:
        messages.error(request, "Профиль уже объединён или удалён.")
        return redirect(back)
    a, b = found[ids[0]], found[ids[1]]
    if request.POST.get("action") == "different":
        merge_service.mark_different(a, b, request.user)
        messages.success(request, f"{a.full_name} и {b.full_name}: отмечено, что это разные люди.")
        return redirect(back)
    keep_id = request.POST.get("keep", "")
    if not keep_id.isdecimal() or int(keep_id) not in found:
        messages.error(request, "Выберите, какой профиль оставить.")
        return redirect(back)
    keep = found[int(keep_id)]
    other = b if keep is a else a
    surname = request.POST.get("surname", "").strip() or None
    if surname and surname not in (a.last_name, b.last_name):
        surname = None
    try:
        merge_service.merge(keep, other, current_last_name=surname,
                            typo=merge_service.pair_kind(a, b) == merge_service.TYPO)
    except merge_service.MergeError as exc:
        messages.error(request, str(exc))
        return redirect(back)
    messages.success(request, f"Объединено в профиль «{keep.full_name}». Прежние фамилии: {keep.former_names or '—'}.")
    return redirect(back)


@login_required
@require_POST
def merge_coaches(request):
    _federation(request)
    ids = [int(x) for x in request.POST.getlist("coach") if x.isdecimal()]
    keep_id = request.POST.get("keep", "")
    coaches = {c.pk: c for c in Coach.objects.filter(pk__in=ids)}
    if not keep_id.isdecimal() or int(keep_id) not in coaches or len(coaches) < 2:
        messages.error(request, "Отметьте минимум двух тренеров и выберите, какого оставить.")
        return redirect(reverse("athletes:review") + "?tab=coaches")
    keep = coaches[int(keep_id)]
    merged = coach_tools.merge_coaches(
        keep, [c for c in coaches.values() if c.pk != keep.pk], request.POST.get("last", ""),
        request.POST.get("first", ""), request.POST.get("middle", ""))
    messages.success(request, f"Объединено записей: {merged + 1} → «{keep}». Ученики перенесены.")
    return redirect(reverse("athletes:review") + "?tab=coaches")


@login_required
@require_POST
def review_decide(request, pk):
    _federation(request)
    item = get_object_or_404(AthleteChangeRequest, pk=pk, status=AthleteChangeRequest.Status.PENDING)
    comment = request.POST.get("comment", "")
    if request.POST.get("action") == "accept":
        change_service.accept(item, request.user, comment)
        messages.success(request, f"Правка принята: карточка «{item.athlete}» обновлена.")
    else:
        change_service.reject(item, request.user, comment)
        messages.success(request, f"Правка для «{item.athlete}» отклонена.")
    return redirect(reverse("athletes:review") + "?tab=athletes")


@login_required
@require_POST
def guests_bulk(request):
    """«Из онлайна»: связать всех с точным совпадением или не переносить всех (всё или одно соревнование)."""
    _federation(request)
    comp = request.POST.get("comp", "")
    comp_id = int(comp) if comp.isdecimal() else None
    guests = list(guest_service.queue(comp_id))
    if request.POST.get("action") == "link_all":
        linked, problems = guest_service.link_all(guests)
        messages.success(request, f"Связано со спортсменами базы: {linked}. Остальных проверьте вручную.")
        for p in problems[:10]:
            messages.error(request, p)
    elif request.POST.get("action") == "skip_all":
        n = guest_service.skip_all(guests)
        messages.success(request, f"Не переносить: {n} участников остаются без карточки.")
    return redirect(reverse("athletes:review") + "?tab=online" + (f"&comp={comp_id}" if comp_id else ""))


@login_required
@require_POST
def guest_decide(request, pk):
    """«Правки → Из онлайна»: связать участника без карточки со спортсменом базы, добавить в базу или не переносить."""
    _federation(request)
    guest = get_object_or_404(Athlete, pk=pk, status=Athlete.Status.GUEST)
    action = request.POST.get("action", "")
    name = guest.full_name
    try:
        if action == "link":
            athlete = get_object_or_404(Athlete, pk=request.POST.get("athlete") or 0)
            moved = guest_service.link(guest, athlete)
            messages.success(request, f"«{name}» связан с {athlete.full_name} из базы: стартов перенесено {moved}.")
        elif action == "promote":
            raw = request.POST.get("birth_date", "")
            try:
                birth = date.fromisoformat(raw) if raw else None
            except ValueError:
                birth = None
            region = Region.objects.filter(pk=request.POST.get("region") or 0).first()
            guest_service.promote(guest, birth_date=birth, region=region,
                                  middle_name=request.POST.get("middle_name", ""),
                                  last_name_lat=request.POST.get("last_name_lat", ""),
                                  first_name_lat=request.POST.get("first_name_lat", ""),
                                  coaches_text=request.POST.get("coaches_text", ""),
                                  confirm_different=bool(request.POST.get("confirm_different")))
            messages.success(request, f"«{name}» добавлен в базу федерации, его старты в карточке.")
        elif action == "skip":
            guest_service.skip(guest)
            messages.success(request, f"«{name}» остаётся без карточки.")
    except guest_service.GuestError as exc:
        messages.error(request, f"{name}: {exc}")
    return redirect(reverse("athletes:review") + "?tab=online")
