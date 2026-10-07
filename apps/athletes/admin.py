from datetime import date

from django import forms
from django.contrib import admin, messages
from django.utils.html import format_html

from .admin_import import AthleteImport, CoachImport, SchoolImport
from .models import (Athlete, AthleteChangeRequest, AthleteDocument, Coach, DocumentSubmission, PersonalBest,
                     SeasonBest, SportsSchool)
from .services import coach_tools
from .services.athletes_db import find_duplicate


class AthleteDocumentInline(admin.TabularInline):
    model = AthleteDocument
    extra = 0
    fields = ["kind", "number", "issued_on", "valid_until", "file"]


class PersonalBestInline(admin.TabularInline):
    model = PersonalBest
    extra = 0
    autocomplete_fields = ["discipline"]
    fields = ["discipline", "result", "wind", "date", "competition", "source"]


class SeasonBestInline(PersonalBestInline):
    model = SeasonBest
    fields = PersonalBestInline.fields


class AthleteForm(forms.ModelForm):
    class Meta:
        model = Athlete
        fields = "__all__"

    def clean(self):
        data = super().clean()
        last, first, birth = data.get("last_name"), data.get("first_name"), data.get("birth_date")
        if last and first and birth and not self.instance.pk:
            dup = find_duplicate(last, first, birth)
            if dup:
                raise forms.ValidationError(
                    f"Такой спортсмен уже есть: {dup} ({dup.birth_date:%d.%m.%Y}, {dup.affiliation}), № {dup.pk}. "
                    "Откройте его карточку вместо создания нового."
                )
        if data.get("region2") and data.get("region2") == data.get("region"):
            self.add_error("region2", "Вторая принадлежность совпадает с первой.")
        return data


@admin.register(Athlete)
class AthleteAdmin(AthleteImport, admin.ModelAdmin):
    form = AthleteForm
    list_per_page = 100
    list_display = ["id", "last_name", "first_name", "birth_year", "sex", "affiliation_display", "school", "rank",
                    "license_status", "antidoping_status", "status"]
    list_display_links = ["id", "last_name"]
    list_filter = ["sex", "status", "rank", "region", "school"]
    search_fields = ["last_name", "first_name", "last_name_lat", "id"]
    autocomplete_fields = ["citizenship", "region", "region2", "school", "school2", "coaches",
                           "main_disciplines"]
    inlines = [AthleteDocumentInline, PersonalBestInline, SeasonBestInline]
    fieldsets = [
        (None, {"fields": [("last_name", "first_name", "middle_name"), ("last_name_lat", "first_name_lat"),
                           ("sex", "birth_date"), "status"]}),
        ("Принадлежность", {"fields": [("region", "region2"), ("region2_until", "region2_contract"), "citizenship"]}),
        ("Учреждение и тренеры", {"fields": [("school", "school2"), "coaches", "coaches_text"]}),
        ("Спорт", {"fields": [("rank", "rank_date"), "main_disciplines", "photo"]}),
        ("Только для администратора", {"fields": ["id_document"], "classes": ["collapse"]}),
    ]

    actions = ["both_next_year", "both_this_year", "license_this_year", "license_next_year", "nada_this_year",
               "nada_next_year"]

    def _issue(self, request, queryset, kind, year):
        """Выдать документ выбранным спортсменам до 31.12 указанного года (если такого ещё нет).
        Дубли в базе (несколько документов с одной датой) не мешают: смотрим только, есть ли документ."""
        until = date(year, 12, 31)
        athlete_ids = list(queryset.values_list("pk", flat=True))
        have = set(AthleteDocument.objects.filter(kind=kind, valid_until=until, athlete_id__in=athlete_ids)
                   .values_list("athlete_id", flat=True))
        missing = [AthleteDocument(athlete_id=pk, kind=kind, valid_until=until) for pk in athlete_ids if pk not in have]
        AthleteDocument.objects.bulk_create(missing)
        label = AthleteDocument.Kind(kind).label
        self.message_user(request, f"{label} до {until:%d.%m.%Y}: выдано {len(missing)}, "
                                   f"уже было {len(athlete_ids) - len(missing)}.", messages.SUCCESS)

    @admin.action(description="Лицензия БФЛА и НАДА до конца следующего года")
    def both_next_year(self, request, queryset):
        self._issue(request, queryset, AthleteDocument.Kind.LICENSE, date.today().year + 1)
        self._issue(request, queryset, AthleteDocument.Kind.NADA, date.today().year + 1)

    @admin.action(description="Лицензия БФЛА и НАДА до конца текущего года")
    def both_this_year(self, request, queryset):
        self._issue(request, queryset, AthleteDocument.Kind.LICENSE, date.today().year)
        self._issue(request, queryset, AthleteDocument.Kind.NADA, date.today().year)

    @admin.action(description="Лицензия БФЛА до конца текущего года")
    def license_this_year(self, request, queryset):
        self._issue(request, queryset, AthleteDocument.Kind.LICENSE, date.today().year)

    @admin.action(description="Лицензия БФЛА до конца следующего года")
    def license_next_year(self, request, queryset):
        self._issue(request, queryset, AthleteDocument.Kind.LICENSE, date.today().year + 1)

    @admin.action(description="Сертификат НАДА до конца текущего года")
    def nada_this_year(self, request, queryset):
        self._issue(request, queryset, AthleteDocument.Kind.NADA, date.today().year)

    @admin.action(description="Сертификат НАДА до конца следующего года")
    def nada_next_year(self, request, queryset):
        self._issue(request, queryset, AthleteDocument.Kind.NADA, date.today().year + 1)

    @admin.display(description="г.р.", ordering="birth_date")
    def birth_year(self, obj):
        return obj.birth_date.year

    @admin.display(description="принадлежность", ordering="region__name")
    def affiliation_display(self, obj):
        return obj.affiliation

    def _document_status(self, obj, kinds):
        """Действует ли документ сегодня: «до 31.12.2026» зелёным, иначе красным «нет» или «истёк»."""
        today = date.today()
        docs = [d for d in obj.documents.all() if d.kind in kinds]
        valid = [d for d in docs if d.valid_on(today)]
        if valid:
            best = max(valid, key=lambda d: d.valid_until)
            return format_html('<span style="color:#1d6b3a">до {}</span>', best.valid_until.strftime("%d.%m.%Y"))
        if docs:
            last = max(docs, key=lambda d: d.valid_until)
            return format_html('<span style="color:#8f1c13">истёк {}</span>', last.valid_until.strftime("%d.%m.%Y"))
        return format_html('<span style="color:#8f1c13">нет</span>')

    @admin.display(description="лицензия")
    def license_status(self, obj):
        return self._document_status(obj, (AthleteDocument.Kind.LICENSE,))

    @admin.display(description="антидопинг")
    def antidoping_status(self, obj):
        return self._document_status(obj, AthleteDocument.ANTIDOPING)

    def get_queryset(self, request):
        return super().get_queryset(request).select_related("region", "region2", "school").prefetch_related(
            "documents")


@admin.register(AthleteDocument)
class AthleteDocumentAdmin(admin.ModelAdmin):
    list_display = ["athlete", "kind", "number", "issued_on", "valid_until"]
    list_filter = ["kind"]
    search_fields = ["athlete__last_name", "number"]
    autocomplete_fields = ["athlete"]
    date_hierarchy = "valid_until"


@admin.register(Coach)
class CoachAdmin(CoachImport, admin.ModelAdmin):
    list_display = ["last_name", "first_name", "middle_name", "school", "category"]
    exclude = ["region"]
    search_fields = ["last_name", "first_name"]
    autocomplete_fields = ["school"]
    actions = ["merge_selected"]

    @admin.action(description="Объединить выбранных тренеров в одного (с самым полным ФИО)")
    def merge_selected(self, request, queryset):
        coaches = list(queryset)
        if len({c.last_name.casefold() for c in coaches}) != 1 or len(coaches) < 2:
            self.message_user(request, "Выберите минимум двух тренеров с одной фамилией.", messages.ERROR)
            return
        keep = max(coaches, key=lambda c: (len(c.first_name) + len(c.middle_name), c.athletes.count()))
        merged = coach_tools.merge_coaches(keep, coaches)
        self.message_user(request, f"Объединено записей: {merged + 1} → «{keep}».", messages.SUCCESS)


@admin.register(SportsSchool)
class SportsSchoolAdmin(SchoolImport, admin.ModelAdmin):
    list_display = ["name", "kind", "region"]
    list_filter = ["region", "kind"]
    search_fields = ["name"]


@admin.register(AthleteChangeRequest)
class AthleteChangeRequestAdmin(admin.ModelAdmin):
    list_display = ["athlete", "organization", "status", "created_at", "reviewed_by"]
    list_filter = ["status", "organization"]
    search_fields = ["athlete__last_name"]
    readonly_fields = ["athlete", "organization", "proposed_by", "changes", "comment", "reviewed_by", "reviewed_at"]


@admin.register(DocumentSubmission)
class DocumentSubmissionAdmin(admin.ModelAdmin):
    list_display = ["athlete", "kind", "organization", "status", "valid_until", "created_at"]
    list_filter = ["status", "kind", "organization"]
    search_fields = ["athlete__last_name"]
    readonly_fields = ["athlete", "organization", "submitted_by", "kind", "file", "number", "issued_on", "region2",
                       "comment", "reviewed_by", "reviewed_at", "created_at"]
