"""Заявка иностранного спортсмена: публичная форма, страница статуса и проверка секретарём."""

from datetime import date

from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.cache import cache
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from apps.accounts.uploads import MB, UploadError, check_image, check_size
from apps.competitions.models import Competition

from .models import ForeignApplication
from .services import foreign
from .views import _organizer_only

MAX_FILE = 10 * MB
PER_HOUR = 20      # заявок с одного адреса в час: защита от спама

COUNTRIES = ["Азербайджан", "Армения", "Германия", "Грузия", "Израиль", "Индия", "Казахстан", "Кыргызстан", "Латвия",
             "Литва", "Молдова", "Монголия", "Польша", "Россия", "Сербия", "Таджикистан", "Туркменистан", "Турция",
             "Узбекистан", "Китай", "Кения", "Эфиопия", "Иран", "ОАЭ", "Вьетнам"]


def _check_file(f) -> None:
    check_size(f, MAX_FILE, "Файл / File")
    name = f.name.lower()
    if name.endswith(".pdf"):
        f.seek(0)
        head = f.read(5)
        f.seek(0)
        if head != b"%PDF-":
            raise UploadError("это не PDF / not a PDF file")
    elif name.endswith((".jpg", ".jpeg", ".png")):
        check_image(f)
    else:
        raise UploadError("только PDF, JPG или PNG / PDF, JPG or PNG only")


class ForeignForm(forms.ModelForm):
    website = forms.CharField(required=False)          # ловушка для ботов: человек это поле не видит

    class Meta:
        model = ForeignApplication
        fields = ["last_name", "first_name", "last_name_lat", "first_name_lat", "sex", "birth_date", "country", "club",
                  "coach", "email", "phone", "wa_url", "antidoping_kind", "antidoping_agency", "antidoping_until",
                  "antidoping_file", "insurance_file", "note"]
        labels = {
            "last_name": "Фамилия / Last name", "first_name": "Имя / First name",
            "last_name_lat": "Фамилия латиницей / Last name (Latin)", "first_name_lat": "Имя латиницей / First name (Latin)",
            "sex": "Пол / Sex", "birth_date": "Дата рождения / Date of birth", "country": "Страна / Country",
            "wa_url": "Ссылка на профиль World Athletics / World Athletics profile link",
            "club": "Клуб / Club", "coach": "Тренер / Coach", "email": "E-mail", "phone": "Телефон / Phone",
            "antidoping_kind": "Антидопинговый сертификат / Anti-doping certificate",
            "antidoping_agency": "Агентство (если национальное) / Agency (if national)",
            "antidoping_until": "Действует до / Valid until",
            "antidoping_file": "Файл сертификата (PDF, JPG, PNG) / Certificate file",
            "insurance_file": "Медицинская страховка (по желанию) / Medical insurance (optional)",
            "note": "Комментарий / Comment",
        }
        widgets = {
            "birth_date": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
            "antidoping_until": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
            "country": forms.TextInput(attrs={"list": "countries", "autocomplete": "country-name"}),
            "note": forms.Textarea(attrs={"rows": 2}),
            "sex": forms.RadioSelect,
            "wa_url": forms.URLInput(attrs={"placeholder": "https://worldathletics.org/athletes/..."}),
        }
        help_texts = {"wa_url": "Обязательно. Найдите себя на worldathletics.org и скопируйте адрес страницы. "
                                "/ Required: find yourself on worldathletics.org and copy the page address."}

    def clean_birth_date(self):
        value = self.cleaned_data["birth_date"]
        if not (1920 <= value.year <= date.today().year - 8):
            raise forms.ValidationError("Проверьте дату рождения. / Check the date of birth.")
        return value

    def clean_country(self):
        value = " ".join(self.cleaned_data["country"].split())
        if value.lower() in ("беларусь", "belarus", "рб", "blr"):
            raise forms.ValidationError("Спортсменов Беларуси заявляет их команда. / Belarusian athletes are entered by their team.")
        return value

    def clean_wa_url(self):
        from urllib.parse import urlparse

        value = self.cleaned_data["wa_url"].strip()
        url = urlparse(value)
        if (url.scheme not in ("http", "https") or url.hostname not in ("worldathletics.org", "www.worldathletics.org")
                or not url.path.startswith("/athletes/") or len(url.path.strip("/").split("/")) < 3):
            raise forms.ValidationError("Нужна ссылка на страницу спортсмена на worldathletics.org, например "
                                        "https://worldathletics.org/athletes/latvia/... "
                                        "/ A link to your athlete page on worldathletics.org is required.")
        return value

    def clean_antidoping_agency(self):
        value = self.cleaned_data.get("antidoping_agency", "").strip()
        if self.cleaned_data.get("antidoping_kind") == ForeignApplication.Antidoping.NADA and not value:
            raise forms.ValidationError("Укажите агентство. / Name the agency.")
        return value

    def _file(self, name):
        f = self.cleaned_data.get(name)
        if f:
            try:
                _check_file(f)
            except UploadError as exc:
                raise forms.ValidationError(str(exc)) from exc
        return f

    def clean_antidoping_file(self):
        return self._file("antidoping_file")

    def clean_insurance_file(self):
        return self._file("insurance_file")


def _choices_from_post(post, events) -> list[foreign.EventChoice]:
    return [foreign.EventChoice(e, post.get(f"pb_{e.pk}", "")[:20], post.get(f"sb_{e.pk}", "")[:20])
            for e in events if post.get(f"ev_{e.pk}")]


def _client_ip(request) -> str:
    return (request.META.get("HTTP_X_FORWARDED_FOR", "").split(",")[0].strip() or request.META.get("REMOTE_ADDR", ""))


def apply(request, competition_id):
    competition = get_object_or_404(Competition, pk=competition_id, published=True)
    if not competition.foreign_entries:
        raise Http404
    is_open = foreign.form_open(competition)
    events = list(competition.events.exclude(discipline__group="relay")
                  .select_related("discipline", "age_group").order_by("sex", "discipline__sort_order"))
    form = ForeignForm(request.POST or None, request.FILES or None)
    errors = []
    # Что спортсмен уже вписал в виды: при ошибке форма заполняется снова
    posted = {k: v[:20] for k, v in request.POST.items() if k.split("_")[0] in ("ev", "pb", "sb") and v}
    if request.method == "POST" and is_open:
        key = f"foreign-apply:{_client_ip(request)}"
        if request.POST.get("website"):
            raise Http404
        if (cache.get(key) or 0) >= PER_HOUR:
            errors.append("Слишком много заявок с этого адреса, попробуйте через час. / Too many entries, try again later.")
        elif form.is_valid():
            data = form.cleaned_data
            sex_events = [e for e in events if e.sex == data["sex"]]
            errors, choices = foreign.check(
                competition, sex=data["sex"], birth_date=data["birth_date"], antidoping_until=data["antidoping_until"],
                choices=_choices_from_post(request.POST, sex_events), last_name=data["last_name"],
                first_name=data["first_name"])
            if not errors:
                fields = {k: (v if v is not None else "") for k, v in data.items() if k != "website"}
                app = foreign.save_application(competition, fields, choices)
                cache.set(key, (cache.get(key) or 0) + 1, 3600)
                link = request.build_absolute_uri(reverse("entries:foreign_status", args=[app.token]))
                foreign.notify(app, link)
                return redirect("entries:foreign_status", token=app.token)
    return render(request, "entries/foreign_apply.html", {
        "competition": competition, "form": form, "events": events, "errors": errors, "posted": posted,
        "is_open": is_open, "countries": COUNTRIES, "max_events": foreign.MAX_EVENTS,
    })


def status(request, token):
    app = get_object_or_404(ForeignApplication.objects.select_related("competition"), token=token)
    if request.method == "POST" and request.POST.get("action") == "withdraw" and app.status == app.Status.PENDING:
        app.status = app.Status.WITHDRAWN
        app.save(update_fields=["status"])
        return redirect("entries:foreign_status", token=token)
    return render(request, "entries/foreign_status.html", {
        "app": app, "items": app.events.select_related("event__discipline", "event__age_group"),
        "competition": app.competition,
    })


@login_required
def organizer_list(request, competition_id):
    competition = get_object_or_404(Competition, pk=competition_id)
    _organizer_only(request, competition)
    apps = list(competition.foreign_applications.prefetch_related("events__event__discipline", "events__event__age_group")
                .order_by("status", "-created_at"))
    for app in apps:
        app.valid_on_start = app.antidoping_until >= competition.start_date
    return render(request, "entries/foreign_list.html", {
        "competition": competition, "apps": apps,
        "form_url": request.build_absolute_uri(reverse("entries:foreign_apply", args=[competition.pk])),
    })


@login_required
@require_POST
def organizer_decide(request, pk):
    app = get_object_or_404(ForeignApplication.objects.select_related("competition"), pk=pk)
    _organizer_only(request, app.competition)
    back = reverse("entries:foreign_list", args=[app.competition_id]) + f"#app-{app.pk}"
    action = request.POST.get("action")
    if action == "accept" and app.status in (app.Status.PENDING, app.Status.REJECTED):
        if app.status == app.Status.REJECTED and app.athlete_id:
            messages.error(request, "Заявка уже принималась и была снята: пусть спортсмен подаст новую.")
            return redirect(back)
        rows = foreign.accept(app, request.user)
        messages.success(request, f"{app.full_name}: принята, видов {len(rows)}.")
    elif action == "reject" and app.status in (app.Status.PENDING, app.Status.ACCEPTED):
        foreign.reject(app, request.POST.get("reason", ""), request.user)
        messages.success(request, f"{app.full_name}: отклонена.")
    else:
        return redirect(back)
    app.refresh_from_db()
    if foreign.notify(app, request.build_absolute_uri(reverse("entries:foreign_status", args=[app.token]))):
        messages.success(request, "Спортсмену отправлено письмо.")
    return redirect(back)
