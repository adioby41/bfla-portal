"""Правки спортсменов: представитель команды предлагает, администратор федерации принимает или отклоняет."""

from datetime import date

from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from apps.accounts.roles import is_federation_admin, user_organization
from apps.entries.services.checks import organization_athletes

from .models import Athlete, AthleteChangeRequest, AthleteDocument, DocumentSubmission
from .services import changes as change_service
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
    requests_ = AthleteChangeRequest.objects.filter(organization=organization).select_related("athlete")[:50]
    documents = DocumentSubmission.objects.filter(organization=organization).select_related(
        "athlete", "region2")[:50]
    return render(request, "athletes/my_athletes.html", {
        "organization": organization, "rows": rows, "q": q, "requests": requests_, "documents": documents,
        "today": today})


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
            return redirect("athletes:my")
    return render(request, "athletes/propose.html", {"athlete": athlete, "form": form, "pending": pending})


def _federation(request):
    if not is_federation_admin(request.user):
        raise PermissionDenied("Только для администратора федерации")


@login_required
def review_list(request):
    _federation(request)
    status = request.GET.get("status", AthleteChangeRequest.Status.PENDING)
    items = AthleteChangeRequest.objects.filter(status=status).select_related(
        "athlete", "organization", "proposed_by", "reviewed_by")[:200]
    return render(request, "athletes/review.html", {"items": items, "status": status,
                                                    "statuses": AthleteChangeRequest.Status.choices})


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
    return redirect("athletes:review")
