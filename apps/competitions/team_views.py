"""Список команд спартакиады ДЮСШ: смотрят все, правят представители областей (свою область) и секретарь."""

from django.contrib import messages
from django.contrib.auth.tokens import default_token_generator
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.validators import validate_email
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_encode

from apps.accounts.models import Region
from apps.athletes.models import SportsSchool

from .models import Competition, CompetitionTeam
from .services import school_teams as svc


def _link_for(request):
    def link(user, needs_password):
        if needs_password:
            return request.build_absolute_uri(reverse("password_reset_confirm", kwargs={
                "uidb64": urlsafe_base64_encode(force_bytes(user.pk)),
                "token": default_token_generator.make_token(user)}))
        return request.build_absolute_uri(reverse("login"))
    return link


def _clean_email(raw: str) -> str:
    email = (raw or "").strip().lower()
    if email:
        try:
            validate_email(email)
        except ValidationError:
            raise svc.TeamError(f"Проверьте почту: {email}")
    return email


def teams(request, pk):
    competition = get_object_or_404(Competition, pk=pk, published=True)
    if not competition.school_teams:
        raise Http404
    region_ids = svc.editable_region_ids(request.user, competition)
    if request.method == "POST":
        if region_ids == set():
            raise PermissionDenied("Список правят представители областей и секретарь")
        try:
            _post(request, competition, region_ids)
        except svc.TeamError as exc:
            messages.error(request, str(exc))
        return redirect("competitions:teams", pk=competition.pk)

    items = list(competition.school_team_list.select_related("school__region", "school__organization"))
    by_region: dict = {}
    for t in items:
        t.editable = svc.can_edit_team(region_ids, t.school.region_id)
        t.has_account = bool(t.school.organization_id and t.school.organization.members.filter(user__last_login__isnull=False).exists())
        by_region.setdefault(t.school.region, []).append(t)
    regions = Region.objects.filter(kind__in=[Region.Kind.OBLAST, Region.Kind.CITY])
    if region_ids is not None:
        regions = regions.filter(pk__in=region_ids)
    taken = {t.school_id for t in items}
    schools = SportsSchool.objects.filter(region__in=regions).exclude(pk__in=taken).select_related("region")
    return render(request, "competitions/teams.html", {
        "competition": competition,
        "by_region": sorted(by_region.items(), key=lambda kv: (kv[0].sort_order, kv[0].name)),
        "can_edit": region_ids != set(),
        "number_editable": region_ids is None,
        "regions": regions,
        "schools": schools,
        "categories": CompetitionTeam.Category.choices,
        "count": {"city": sum(1 for t in items if t.category == "city"),
                  "district": sum(1 for t in items if t.category == "district")},
    })


def _post(request, competition, region_ids):
    action = request.POST.get("action")
    link = _link_for(request)
    if action == "add":
        school_id = request.POST.get("school")
        if school_id:
            school = get_object_or_404(SportsSchool, pk=school_id)
        else:
            name = request.POST.get("new_name", "").strip()
            region = Region.objects.filter(pk=request.POST.get("region") or 0).first()
            if not name or region is None:
                raise svc.TeamError("Выберите школу из списка или впишите название новой и область")
            if not svc.can_edit_team(region_ids, region.pk):
                raise PermissionDenied
            school, _ = SportsSchool.objects.get_or_create(
                name=name, region=region, defaults={"full_name": request.POST.get("full_name", "").strip()})
        if not svc.can_edit_team(region_ids, school.region_id):
            raise PermissionDenied("Можно добавлять только школы своей области")
        if CompetitionTeam.objects.filter(competition=competition, school=school).exists():
            raise svc.TeamError(f"{school} уже в списке")
        full_name = request.POST.get("full_name", "").strip()
        if full_name and not school.full_name:
            school.full_name = full_name
            school.save(update_fields=["full_name"])
        email = _clean_email(request.POST.get("email"))
        team = CompetitionTeam.objects.create(
            competition=competition, school=school, email=email, added_by=request.user,
            category=request.POST.get("category") if request.POST.get("category") in ("city", "district") else "city")
        svc.renumber(competition)
        team.refresh_from_db()
        if email:
            svc.send_invite(team, link)
            messages.success(request, f"{team.label}: приглашение отправлено на {email}")
        else:
            messages.success(request, f"{team.label} добавлена. Укажите почту, чтобы школа могла подать заявку")
        return
    team = get_object_or_404(CompetitionTeam, pk=request.POST.get("team"), competition=competition)
    if not svc.can_edit_team(region_ids, team.school.region_id):
        raise PermissionDenied("Это школа другой области")
    if action == "delete":
        if team.school.organization_id and competition.entries.filter(organization=team.school.organization_id).exists():
            raise svc.TeamError(f"{team.label} уже подала заявку: сначала её нужно отозвать")
        team.delete()
        svc.renumber(competition)
        messages.success(request, "Школа убрана из списка")
    elif action == "save":
        category = request.POST.get("category")
        if category in ("city", "district"):
            team.category = category
        email = _clean_email(request.POST.get("email"))
        resend = email and email != team.email
        team.email = email
        if region_ids is None and request.POST.get("number", "").isdigit():
            team.number = int(request.POST["number"])  # секретарь может поставить номер вручную
        team.save()
        full_name = request.POST.get("full_name", "").strip()
        if full_name != team.school.full_name:
            team.school.full_name = full_name
            team.school.save(update_fields=["full_name"])
        if region_ids is not None or not request.POST.get("number", "").isdigit():
            svc.renumber(competition)
        if resend:
            svc.send_invite(team, link)
            messages.success(request, f"{team.label}: приглашение отправлено на {email}")
        else:
            messages.success(request, "Сохранено")
    elif action == "invite":
        svc.send_invite(team, link)
        messages.success(request, f"{team.label}: приглашение отправлено ещё раз на {team.email}")
