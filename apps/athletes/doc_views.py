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
from django.urls import reverse
from django.utils._os import safe_join
from django.views.decorators.http import require_POST

from apps.accounts.models import Region
from apps.accounts.roles import can_manage, is_federation_admin, is_organizer, user_organization
from apps.accounts.uploads import UploadError, check_document
from apps.entries.services.checks import organization_athletes

from .models import DocumentSubmission
from .services import submissions

MAX_FILE_MB = 10
ALLOWED_EXT = {".pdf", ".jpg", ".jpeg", ".png", ".heic"}
# Эти папки открыты всем (картинки, положения, фото), остальное только по правам
# Фотофиниш и фото заступов показывает публичная страница «Онлайн»
PUBLIC_PREFIXES = ("competitions/", "athletes/", "photofinish/", "fouls/")


def _check_file(f):
    if Path(f.name).suffix.lower() not in ALLOWED_EXT:
        raise forms.ValidationError("Нужен файл PDF или фото (JPG, PNG).")
    if f.size > MAX_FILE_MB * 1024 * 1024:
        raise forms.ValidationError(f"Файл больше {MAX_FILE_MB} МБ.")
    try:
        check_document(f, MAX_FILE_MB * 1024 * 1024)
    except UploadError as exc:
        raise forms.ValidationError(str(exc)) from exc
    return f


class SubmissionForm(forms.Form):
    """Три независимых блока. Можно прислать любой набор сразу: членский, НАДА и договор одним письмом."""

    DATE = forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d")

    license_file = forms.FileField(label="Оплата членского взноса (файл)", required=False)
    license_valid_until = forms.DateField(label="Действует до", required=False, widget=DATE,
                                          help_text="Если знаете. Иначе проставит федерация")
    nada_file = forms.FileField(label="Сертификат НАДА (файл)", required=False)
    nada_number = forms.CharField(label="Номер сертификата", required=False, max_length=50)
    nada_valid_until = forms.DateField(label="Действует до", required=False, widget=DATE)
    contract_file = forms.FileField(label="Договор о сотрудничестве (файл)", required=False)
    contract_region2 = forms.ModelChoiceField(Region.objects.none(), label="Вторая область по договору",
                                              required=False)
    contract_valid_until = forms.DateField(label="Договор действует до", required=False, widget=DATE)
    comment = forms.CharField(label="Комментарий для федерации", required=False,
                              widget=forms.Textarea(attrs={"rows": 2}))

    def __init__(self, athlete, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.athlete = athlete
        self.fields["contract_region2"].queryset = Region.objects.exclude(kind=Region.Kind.COUNTRY).exclude(
            pk=athlete.region_id)

    def clean(self):
        data = super().clean()
        today = date.today()
        if not any(data.get(k) for k in ("license_file", "nada_file", "contract_file")):
            raise forms.ValidationError("Приложите хотя бы один документ.")
        for key in ("license_file", "nada_file", "contract_file"):
            if data.get(key):
                try:
                    _check_file(data[key])
                except forms.ValidationError as exc:
                    self.add_error(key, exc)
        for key in ("license_valid_until", "nada_valid_until"):
            if data.get(key) and data[key] < today:
                self.add_error(key, "Срок уже истёк.")
        if data.get("contract_file"):
            if not data.get("contract_region2"):
                self.add_error("contract_region2", "Укажите вторую область из договора.")
            if not data.get("contract_valid_until"):
                self.add_error("contract_valid_until", "У договора есть срок действия, укажите дату.")
            elif data["contract_valid_until"] < today:
                self.add_error("contract_valid_until", "Договор уже истёк.")
        return data

    def items(self) -> list[DocumentSubmission]:
        """Заявки на документы по заполненным блокам (не сохранённые)."""
        d = self.cleaned_data
        K = DocumentSubmission.Kind
        result = []
        if d.get("license_file"):
            result.append(DocumentSubmission(kind=K.LICENSE, file=d["license_file"],
                                             valid_until=d.get("license_valid_until"), comment=d["comment"]))
        if d.get("nada_file"):
            result.append(DocumentSubmission(kind=K.NADA, file=d["nada_file"], number=d.get("nada_number", ""),
                                             valid_until=d.get("nada_valid_until"), comment=d["comment"]))
        if d.get("contract_file"):
            result.append(DocumentSubmission(kind=K.CONTRACT, file=d["contract_file"],
                                             region2=d["contract_region2"],
                                             valid_until=d["contract_valid_until"], comment=d["comment"]))
        return result


@login_required
def submit(request, pk):
    organization = user_organization(request.user)
    if organization is None:
        raise PermissionDenied("Вход не привязан к организации")
    athlete = get_object_or_404(organization_athletes(organization), pk=pk)
    form = SubmissionForm(athlete, request.POST or None, request.FILES or None)
    if request.method == "POST" and form.is_valid():
        items = form.items()
        for item in items:
            item.athlete, item.organization, item.submitted_by = athlete, organization, request.user
            item.save()
        messages.success(request, f"Отправлено в федерацию документов: {len(items)}. Они вступят в силу после проверки.")
        return redirect(reverse("athletes:my") + "?tab=documents")
    history = athlete.submissions.select_related("region2")[:20]
    return render(request, "athletes/submit_document.html", {"athlete": athlete, "form": form, "history": history})


def _federation(request):
    if not is_federation_admin(request.user):
        raise PermissionDenied("Только для администратора федерации")


@login_required
def review_documents(request):
    """Старый адрес: документы теперь вкладка раздела «Правки»."""
    _federation(request)
    return redirect(reverse("athletes:review") + "?tab=documents")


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
            return redirect(reverse("athletes:review") + "?tab=documents")
        if until < date.today():
            messages.error(request, "Дата окончания уже прошла: такой документ принять нельзя.")
            return redirect(reverse("athletes:review") + "?tab=documents")
        submissions.accept(item, request.user, until, comment)
        messages.success(request, f"Принято: {item}. Действует до {until:%d.%m.%Y}.")
    else:
        submissions.reject(item, request.user, comment)
        messages.success(request, f"Отклонено: {item}.")
    return redirect(reverse("athletes:review") + "?tab=documents")


def _may_see_private(user, path: str) -> bool:
    """Закрытый файл: администратор федерации и персонал видят всё. Секретарь видит только документы
    иностранцев, подавших заявку на его соревнование. Организация видит документы, которые прислала сама.
    Документы спортсменов и договоры других команд секретарю не нужны и не показываются."""
    if not user.is_authenticated:
        return False
    if user.is_staff or is_federation_admin(user):
        return True
    if path.startswith("foreign/") and is_organizer(user):
        from django.db.models import Q

        from apps.entries.models import ForeignApplication

        app = (ForeignApplication.objects.select_related("competition")
               .filter(Q(antidoping_file=path) | Q(insurance_file=path)).first())
        if app is not None and can_manage(user, app.competition):
            return True
    organization = user_organization(user)
    return bool(organization) and DocumentSubmission.objects.filter(file=path, organization=organization).exists()


def protected_media(request, path: str):
    """Файлы из MEDIA_ROOT. Картинки и положения открыты всем, закрытые файлы по правам (_may_see_private)."""
    try:
        root = Path(settings.MEDIA_ROOT).resolve()
        full = Path(safe_join(root, path)).resolve()
        # Права проверяем по настоящему пути внутри MEDIA_ROOT, а не по присланному: иначе
        # «athletes/%2e%2e/documents/x.pdf» прошёл бы как открытая папка athletes/ и отдал закрытый документ.
        path = full.relative_to(root).as_posix()
    except Exception:  # noqa: BLE001 — выход за пределы папки
        raise Http404
    if not full.is_file():
        raise Http404
    if path.startswith("judging/"):
        # Подтверждения судей видят сам судья, его регКС, РКС и администратор (ТЗ 7.1)
        from apps.judging.models import CategoryAward, Judge
        from apps.judging.services.access import can_see_private
        judge = (Judge.objects.filter(warecs_file=path).first()
                 or Judge.objects.filter(history__proof=path).first()
                 or Judge.objects.filter(pk__in=CategoryAward.objects.filter(file=path).values("judge")).first())
        if not judge or not can_see_private(request.user, judge):
            raise PermissionDenied("Файл закрыт")
    elif not path.startswith(PUBLIC_PREFIXES):
        if not _may_see_private(request.user, path):
            raise PermissionDenied("Файл закрыт")
    content_type = mimetypes.guess_type(full.name)[0] or "application/octet-stream"
    response = FileResponse(open(full, "rb"), content_type=content_type)
    response["Content-Disposition"] = f'inline; filename="{full.name}"'
    from apps.accounts.uploads import SAFE_HEADERS

    for name, value in SAFE_HEADERS.items():
        if not (name == "Content-Security-Policy" and content_type == "application/pdf"):  # Chrome не покажет PDF
            response[name] = value
    return response
