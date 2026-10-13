"""Новые спортсмены от представителей команд: добавление через сайт и файл, решение администратора."""

from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from apps.accounts.models import Region
from apps.accounts.roles import is_federation_admin, user_organization

from .models import NewAthleteRequest, Sex, SportsSchool
from .services import new_athletes

XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


class NewAthleteForm(forms.Form):
    last_name = forms.CharField(label="Фамилия", max_length=100)
    first_name = forms.CharField(label="Имя", max_length=100)
    middle_name = forms.CharField(label="Отчество", max_length=100, required=False)
    last_name_lat = forms.CharField(label="Фамилия латиницей", max_length=100, required=False)
    first_name_lat = forms.CharField(label="Имя латиницей", max_length=100, required=False)
    sex = forms.ChoiceField(label="Пол", choices=Sex.choices)
    birth_date = forms.DateField(label="Дата рождения", widget=forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"))
    region = forms.ModelChoiceField(Region.objects.all(), label="Принадлежность (область, г.Минск или страна)")
    school = forms.ModelChoiceField(SportsSchool.objects.all(), label="Учреждение", required=False)
    coaches_text = forms.CharField(label="Тренеры", max_length=255, required=False,
                                   help_text="Фамилия и инициалы, например: Петров П.П., Сидорова А.А.")
    comment = forms.CharField(label="Комментарий администратору", max_length=500, required=False,
                              widget=forms.Textarea(attrs={"rows": 2}))


def _organization(request):
    organization = user_organization(request.user)
    if organization is None:
        raise PermissionDenied("Вход не привязан к организации")
    return organization


def _report(result, label: str) -> str:
    """Одна строка итога по заявке: что случилось и что делать."""
    if result.status == "exists":
        a = result.athlete
        return (f"{label}: уже в базе ({a.last_name} {a.first_name}, {a.birth_date:%d.%m.%Y}, {a.affiliation}), "
                "добавлять не нужно")
    if result.status == "requested":
        return f"{label}: {result.note}"
    extra = f" Внимание: {result.note}." if result.note else ""
    return f"{label}: отправлено администратору.{extra}"


@login_required
def add(request):
    organization = _organization(request)
    initial = {"region": organization.region_id} if organization.region_id else {}
    form = NewAthleteForm(request.POST or None, initial=initial)
    if request.method == "POST" and form.is_valid():
        result = new_athletes.submit(organization, request.user, form.cleaned_data, "site")
        label = f"{form.cleaned_data['last_name']} {form.cleaned_data['first_name']}"
        text = _report(result, label)
        (messages.warning if result.status != "created" or result.note else messages.success)(request, text)
        if result.status == "created":
            return redirect(reverse("athletes:my") + "?tab=new")
        return redirect("athletes:add")
    return render(request, "athletes/add_athlete.html", {"form": form, "organization": organization})


@login_required
@require_POST
def upload(request):
    organization = _organization(request)
    uploaded = request.FILES.get("file")
    if uploaded is None:
        messages.error(request, "Выберите файл .xlsx из шаблона.")
        return redirect("athletes:add")
    try:
        rows, errors = new_athletes.parse_file(uploaded.read(), organization)
    except ValueError as exc:
        messages.error(request, str(exc))
        return redirect("athletes:add")
    if errors:
        messages.error(request, "Файл не принят, исправьте строки: " + " | ".join(errors[:10]))
        return redirect("athletes:add")
    created, notes = 0, []
    for row in rows:
        result = new_athletes.submit(organization, request.user, row, "file")
        label = f"Строка {row['line']} ({row['last_name']} {row['first_name']})"
        if result.status == "created":
            created += 1
            if result.note:
                notes.append(_report(result, label))
        else:
            notes.append(_report(result, label))
    messages.success(request, f"Отправлено администратору: {created} из {len(rows)}.")
    if notes:
        messages.warning(request, " | ".join(notes[:15]))
    return redirect(reverse("athletes:my") + "?tab=new")


@login_required
def template(request):
    _organization(request)
    response = HttpResponse(new_athletes.template_file(), content_type=XLSX)
    response["Content-Disposition"] = 'attachment; filename="novye_sportsmeny_shablon.xlsx"'
    return response


@login_required
@require_POST
def decide(request, pk):
    """Администратор федерации: создать спортсмена, связать с найденным в базе или отклонить заявку."""
    if not is_federation_admin(request.user):
        raise PermissionDenied("Только для администратора федерации")
    item = get_object_or_404(NewAthleteRequest, pk=pk, status=NewAthleteRequest.Status.PENDING)
    comment = request.POST.get("comment", "")
    action = request.POST.get("action", "")
    if action in ("create", "existing"):
        athlete = new_athletes.approve(item, request.user, comment, action)
        messages.success(request, f"Заявка принята: «{athlete.full_name}» в базе." if action == "create"
                         else f"Заявка связана с уже существующим «{athlete.full_name}».")
    else:
        new_athletes.reject(item, request.user, comment)
        messages.success(request, f"Заявка «{item.last_name} {item.first_name}» отклонена.")
    return redirect(reverse("athletes:review") + "?tab=new")
