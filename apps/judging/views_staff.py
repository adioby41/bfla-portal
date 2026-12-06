"""Этап 2: соревнования, доска набора, состав, утверждение, ответ судьи, факт работы (ТЗ 5)."""

from datetime import date, timedelta

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from apps.accounts.services import grants
from apps.competitions.models import Competition

from .forms import NeedForm, RespondForm, SetupForm
from .models import Assignment, CompetitionJudging, Judge, JudgeNeed, Level, Position
from .services import access, staffing
from .services.staffing import StaffingError

S = Assignment.Status


def _my_judge(request):
    person = getattr(request.user, "person", None) if request.user.is_authenticated else None
    return getattr(person, "judge", None) if person else None


def _rights(user, cj):
    return {"setup": access.can_setup(user, cj), "propose": access.can_propose(user, cj),
            "approve": access.can_approve(user, cj), "mark": access.can_mark(user, cj)}


@login_required
def competitions(request):
    """Соревнования для судейства: что уже настроено и что можно настроить."""
    user = request.user
    if not (access.can_open_review(user) or "rks_member" in grants.active_roles(user)
            or grants.active(user).filter(role__in=("chief_judge", "chief_secretary")).exists()):
        raise PermissionDenied("Раздел для коллегий и главных судей")
    today = timezone.localdate()
    show_past = request.GET.get("past") == "1"
    qs = Competition.objects.filter(is_test=False).select_related("judging__region").order_by("start_date")
    qs = qs.filter(end_date__lt=today).order_by("-start_date")[:60] if show_past else \
        qs.filter(end_date__gte=today - timedelta(days=14))[:200]
    rows = []
    for c in qs:
        cj = getattr(c, "judging", None)
        if cj is not None:
            r = _rights(user, cj)
            if not any(r.values()):
                continue
            rows.append({"c": c, "cj": cj, "places": staffing.open_places(cj), **r})
        else:
            _, region = staffing.guess_place(c.city)
            if access.can_setup(user, region_id=region.pk if region else None, regional=True) \
                    or access.is_republic(user) or "rks_member" in grants.active_roles(user):
                rows.append({"c": c, "cj": None, "region": region})
    return render(request, "judging/competitions.html", {"rows": rows, "show_past": show_past})


def _cj_or_404(pk):
    c = get_object_or_404(Competition, pk=pk)
    return c, getattr(c, "judging", None)


@login_required
def comp(request, pk):
    c, cj = _cj_or_404(pk)
    user = request.user
    if cj is None:
        settlement, region = staffing.guess_place(c.city)
        if not (access.is_republic(user) or access.can_setup(user, region_id=region.pk if region else None)
                or "rks_member" in grants.active_roles(user)):
            raise PermissionDenied
        form = SetupForm(request.POST or None, instance=CompetitionJudging(competition=c), initial={
            "region": region, "reply_by": staffing.default_reply_by(c),
            "level": Level.REPUBLIC if c.level in ("championship", "cup") else Level.REPUBLIC_YOUTH})
        if request.method == "POST" and form.is_valid():
            new = form.save(commit=False)
            if not access.can_setup(user, region_id=new.region_id, regional=new.regional):
                form.add_error(None, "Этот регион и уровень настраивает другая коллегия.")
            else:
                new.competition, new.settlement, new.created_by = c, settlement, user
                new.save()
                messages.success(request, "Судейство соревнования создано. Добавьте потребность в судьях.")
                return redirect("judging:comp", pk)
        return render(request, "judging/comp_setup.html", {"c": c, "form": form, "region": region})

    rights = _rights(user, cj)
    if not any(rights.values()):
        raise PermissionDenied
    if request.method == "POST":
        _handle(request, cj, rights)
        return redirect(request.get_full_path())

    needs = list(cj.needs.select_related("position", "min_category"))
    live = list(cj.assignments.select_related("judge__person", "position").exclude(
        status__in=(S.CANCELLED,)).order_by("position__order", "judge__person__last_name"))
    for n in needs:
        n.rows = [a for a in live if a.position_id == n.position_id]
        n.filled = sum(1 for a in n.rows if a.status in (S.APPROVED, S.CONFIRMED, S.WORKED) and not a.reserve)
    extra = [a for a in live if a.position_id not in {n.position_id for n in needs}]
    pick = None
    pick_id = request.GET.get("pick")
    if pick_id and rights["propose"]:
        pick = next((n for n in needs if str(n.pk) == pick_id), None)
        if pick:
            pick.cands = staffing.candidates(cj, pick)
    started = c.start_date <= timezone.localdate()
    ch = staffing.chiefs(cj)
    return render(request, "judging/comp.html", {
        "c": c, "cj": cj, "r": rights, "needs": needs, "extra": extra, "pick": pick, "started": started,
        "proposed": [a for a in live if a.status == S.PROPOSED],
        "to_mark": [a for a in live if a.status in (S.APPROVED, S.CONFIRMED, S.WORKED, S.NO_SHOW)],
        "responses": cj.responses.select_related("judge__person", "judge__region"),
        "setup_form": SetupForm(instance=cj) if rights["setup"] else None,
        "need_form": NeedForm() if rights["setup"] else None,
        "chief_judge": ch.get("chief_judge"), "chief_secretary": ch.get("chief_secretary"),
        "judges": Judge.objects.filter(status=Judge.Status.ACTIVE, person__user__isnull=False)
        .select_related("person") if rights["setup"] else [],
        "days": staffing.comp_days(c), "places": staffing.open_places(cj),
    })


def _handle(request, cj, r):
    p, user, act = request.POST, request.user, request.POST.get("action")
    try:
        if act == "setup" and r["setup"]:
            form = SetupForm(p, instance=cj)
            if form.is_valid():
                form.save()
                messages.success(request, "Сохранено.")
            else:
                messages.error(request, "; ".join(e for errs in form.errors.values() for e in errs))
        elif act == "need_add" and r["setup"]:
            form = NeedForm(p)
            if form.is_valid():
                d = form.cleaned_data
                JudgeNeed.objects.update_or_create(cj=cj, position=d["position"], defaults={
                    "count": d["count"], "min_category": d["min_category"]})
        elif act == "need_del" and r["setup"]:
            cj.needs.filter(pk=p.get("need")).delete()
        elif act in ("chief_judge", "chief_secretary") and r["setup"]:
            j = Judge.objects.filter(pk=p.get("judge") or 0).select_related("person__user").first()
            staffing.set_chief(cj, act, j.person.user if j else None, by=user)
            messages.success(request, "Сохранено.")
        elif act == "board" and r["propose"]:
            opening = p.get("open") == "1"
            if opening and not cj.needs.exists():
                raise StaffingError("Сначала добавьте потребность в судьях.")
            first = opening and not cj.board_open
            cj.board_open, cj.staffed = opening, (p.get("staffed") == "1")
            cj.save(update_fields=["board_open", "staffed"])
            if first:
                emails = [j.email for j in Judge.objects.filter(status=Judge.Status.ACTIVE) if j.email and
                          (not cj.regional or j.region_id == cj.region_id)]
                from .services import notify
                notify.board_opened(cj, emails)
            messages.success(request, "Набор открыт: судьи видят старт на доске." if opening and not cj.staffed
                             else "Судьи набраны: старт ушёл с доски набора." if cj.staffed else "Набор закрыт.")
        elif act == "propose" and r["propose"]:
            judge = get_object_or_404(Judge, pk=p.get("judge"))
            pos = get_object_or_404(Position, pk=p.get("position"))
            staffing.propose(cj, judge, pos, by=user)
            messages.success(request, f"{judge} предложен: {pos}.")
        elif act == "unpropose" and r["propose"]:
            staffing.remove_proposal(get_object_or_404(Assignment, pk=p.get("a"), cj=cj), by=user)
        elif act == "approve" and r["approve"]:
            chosen = list(cj.assignments.filter(pk__in=p.getlist("a"), status=S.PROPOSED))
            if not chosen:
                raise StaffingError("Отметьте, кого утверждаете.")
            n = staffing.approve(cj, chosen, by=user)
            messages.success(request, f"Утверждено: {n}. Судьям ушли письма с просьбой подтвердить.")
        elif act == "reject" and r["approve"]:
            staffing.reject(get_object_or_404(Assignment, pk=p.get("a"), cj=cj), by=user,
                            comment=p.get("comment", ""))
        elif act == "mark" and r["mark"]:
            for a in cj.assignments.filter(status__in=(S.APPROVED, S.CONFIRMED, S.WORKED, S.NO_SHOW)):
                res = p.get(f"res-{a.pk}")
                if res not in ("worked", "no_show"):
                    continue
                staffing.mark(a, res == "worked", days=p.getlist(f"days-{a.pk}"),
                              review=p.get(f"review-{a.pk}", ""), by=user)
            messages.success(request, "Факт работы сохранён: отработанное ушло в книжки судей.")
        else:
            raise PermissionDenied
    except StaffingError as exc:
        messages.error(request, str(exc))


@login_required
def board(request):
    """Доска набора и мои назначения судьи."""
    judge = _my_judge(request)
    if judge is None:
        return redirect("judging:become")
    if request.method == "POST":
        p = request.POST
        try:
            if p.get("action") == "respond":
                cj = get_object_or_404(CompetitionJudging, pk=p.get("cj"))
                form = RespondForm(p, days=staffing.comp_days(cj.competition))
                if not form.is_valid():
                    raise StaffingError("Выберите хотя бы одну группу должностей.")
                staffing.respond(cj, judge, form.cleaned_data["groups"], form.cleaned_data["days"],
                                 form.cleaned_data["comment"])
                messages.success(request, "Отклик отправлен. Главный судья увидит его при подборе.")
            elif p.get("action") == "withdraw":
                staffing.withdraw(get_object_or_404(CompetitionJudging, pk=p.get("cj")), judge)
            elif p.get("action") in ("accept", "decline"):
                a = get_object_or_404(Assignment, pk=p.get("a"), judge=judge)
                staffing.reply(a, p.get("action") == "accept", p.get("reason", ""), by=request.user)
                messages.success(request, "Ответ сохранён.")
        except StaffingError as exc:
            messages.error(request, str(exc))
        return redirect("judging:board")
    mine = list(judge.responses.values_list("cj_id", flat=True))
    items = []
    for cj in staffing.visible_for(judge) if judge.status == Judge.Status.ACTIVE else []:
        cj.my = cj.pk in mine
        cj.places = staffing.open_places(cj)
        cj.form = RespondForm(days=staffing.comp_days(cj.competition), prefix=None)
        cj.clash = list(staffing.overlaps(judge, cj))
        items.append(cj)
    today = timezone.localdate()
    assignments = list(judge.assignments.select_related("cj__competition", "position")
                       .filter(cj__competition__end_date__gte=today - timedelta(days=30))
                       .exclude(status=S.PROPOSED).order_by("cj__competition__start_date"))
    return render(request, "judging/board.html", {"judge": judge, "items": items, "assignments": assignments})
