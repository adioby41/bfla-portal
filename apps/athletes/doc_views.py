"""Документы от команд на одобрение федерации и закрытая отдача файлов."""

import mimetypes
from datetime import date
from pathlib import Path

from django import forms
from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.utils._os import safe_join
from django.views.decorators.http import require_POST

from apps.accounts.models import Region
from apps.accounts.roles import is_federation_admin, is_organizer, user_organization
from apps.entries.services.checks import organization_athletes

from .models import DocumentSubmission
from .services import submissions

MAX_FILE_MB = 10
ALLOWED_EXT = {".pdf", ".jpg", ".jpeg", ".png", ".heic"}
# Эти папки открыты всем (картинки, положения, фото), остальное только по правам
PUBLIC_PREFIXES = ("competitions/", "athletes/")


class SubmissionForm(forms.ModelForm):
    class Meta:
        model = DocumentSubmission
        fields = ["kind", "file", "number", "issued_on", "valid_until", "region2", "comment"]
        widgets = {
            "issued_on": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
            "valid_until": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
            "comment": forms.Textarea(attrs={"rows": 2}),
        }
        labels = {"valid_until": "Действует до", "region2": "Вторая область по договору"}

    def __init__(self, athlete, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.athlete = athlete
        self.fields["region2"].queryset = Region.objects.exclude(kind=Region.Kind.COUNTRY).exclude(
            pk=athlete.region_id)
        self.fields["region2"].required = False
        self.fields["valid_until"].help_text = "Для договора обязательно. Для членского и НАДА можно оставить пустым"

    def clean_file(self):
        f = self.cleaned_data["file"]
        if Path(f.name).suffix.lower() not in ALLOWED_EXT:
            raise forms.ValidationError("Нужен файл PDF или фото (JPG, PNG).")
        if f.size > MAX_FILE_MB * 1024 * 1024:
            raise forms.ValidationError(f"Файл больше {MAX_FILE_MB} МБ.")
        return f

    def clean(self):
        data = super().clean()
        if data.get("kind") == DocumentSubmission.Kind.CONTRACT:
            if not data.get("region2"):
                self.add_error("region2", "Укажите вторую область из договора.")
            if not data.get("valid_until"):
                self.add_error("valid_until", "У договора есть срок действия, укажите дату.")
            elif data["valid_until"] < date.today():
                self.add_error("valid_until", "Договор уже истёк.")
        elif data.get("valid_until") and data["valid_until"] < date.today():
            self.add_error("valid_until", "Срок уже истёк.")
        return data


@login_required
def submit(request, pk):
    organization = user_organization(request.user)
    if organization is None:
        raise PermissionDenied("Вход не привязан к организации")
    athlete = get_object_or_404(organization_athletes(organization), pk=pk)
    form = SubmissionForm(athlete, request.POST or None, request.FILES or None)
    if request.method == "POST" and form.is_valid():
        item = form.save(commit=False)
        item.athlete, item.organization, item.submitted_by = athlete, organization, request.user
        if item.kind != DocumentSubmission.Kind.CONTRACT:
            item.region2 = None
        item.save()
        messages.success(request, "Документ отправлен в федерацию. Он вступит в силу после проверки.")
        return redirect("athletes:my")
    history = athlete.submissions.select_related("region2")[:20]
    return render(request, "athletes/submit_document.html", {"athlete": athlete, "form": form, "history": history})


def _federation(request):
    if not is_federation_admin(request.user):
        raise PermissionDenied("Только для администратора федерации")


@login_required
def review_documents(request):
    _federation(request)
    status = request.GET.get("status", DocumentSubmission.Status.PENDING)
    items = list(DocumentSubmission.objects.filter(status=status).select_related(
        "athlete__region", "athlete__region2", "organization", "submitted_by", "region2", "reviewed_by")[:200])
    for item in items:
        item.default_until = item.valid_until or submissions.default_valid_until(item.kind)
    return render(request, "athletes/review_documents.html", {
        "items": items, "status": status, "statuses": DocumentSubmission.Status.choices})


@login_required
@require_POST
def review_document_decide(request, pk):
    _federation(request)
    item = get_object_or_404(DocumentSubmission, pk=pk, status=DocumentSubmission.Status.PENDING)
    comment = request.POST.get("comment", "")
    if request.POST.get("action") == "accept":
        try:
            until = date.fromisoformat(request.POST.get("valid_until", ""))
        except ValueError:
            messages.error(request, "Укажите, до какой даты действует документ.")
            return redirect("athletes:review_documents")
        if until < date.today():
            messages.error(request, "Дата окончания уже прошла: такой документ принять нельзя.")
            return redirect("athletes:review_documents")
        submissions.accept(item, request.user, until, comment)
        messages.success(request, f"Принято: {item}. Действует до {until:%d.%m.%Y}.")
    else:
        submissions.reject(item, request.user, comment)
        messages.success(request, f"Отклонено: {item}.")
    return redirect("athletes:review_documents")


def protected_media(request, path: str):
    """Файлы из MEDIA_ROOT. Картинки и положения открыты всем, остальное (сертификаты, договоры, присланное
    командами) только администратору федерации, организатору, персоналу и организации, приславшей документ."""
    try:
        full = Path(safe_join(settings.MEDIA_ROOT, path))
    except Exception:  # noqa: BLE001 — выход за пределы папки
        raise Http404
    if not full.is_file():
        raise Http404
    if not path.startswith(PUBLIC_PREFIXES):
        user = request.user
        allowed = user.is_authenticated and (user.is_staff or is_federation_admin(user) or is_organizer(user))
        if not allowed and user.is_authenticated:
            organization = user_organization(user)
            allowed = bool(organization) and DocumentSubmission.objects.filter(
                file=path, organization=organization).exists()
        if not allowed:
            raise PermissionDenied("Файл закрыт")
    content_type = mimetypes.guess_type(full.name)[0] or "application/octet-stream"
    response = FileResponse(open(full, "rb"), content_type=content_type)
    response["Content-Disposition"] = f'inline; filename="{full.name}"'
    return response
