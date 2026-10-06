from datetime import datetime

from django.contrib import admin, messages
from django.db import transaction
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import path, reverse
from django.utils import timezone

from .services import import_excel

from .models import AgeGroup, Competition, CompetitionEvent, Discipline


@admin.register(Discipline)
class DisciplineAdmin(admin.ModelAdmin):
    list_display = ["name", "short_name", "group", "unit", "sex", "indoor", "outdoor", "lynx_code", "sort_order"]
    list_filter = ["group", "unit", "sex", "indoor", "outdoor"]
    list_editable = ["sort_order"]
    search_fields = ["name", "short_name", "code"]
    prepopulated_fields = {"code": ["name"]}


class AgeGroupInline(admin.TabularInline):
    model = AgeGroup
    extra = 0


class CompetitionEventInline(admin.TabularInline):
    model = CompetitionEvent
    extra = 0
    autocomplete_fields = ["discipline"]
    fields = ["discipline", "sex", "age_group", "start_at", "team_limit", "standard"]

    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        # В программе выбираются только группы этого соревнования
        if db_field.name == "age_group" and request.resolver_match.kwargs.get("object_id"):
            kwargs["queryset"] = AgeGroup.objects.filter(competition_id=request.resolver_match.kwargs["object_id"])
        return super().formfield_for_foreignkey(db_field, request, **kwargs)


@admin.register(Competition)
class CompetitionAdmin(admin.ModelAdmin):
    list_display = ["name", "level", "season", "city", "start_date", "entries_deadline", "published"]
    list_filter = ["level", "season", "published"]
    search_fields = ["name", "city"]
    date_hierarchy = "start_date"
    inlines = [AgeGroupInline, CompetitionEventInline]
    fieldsets = [
        (None, {"fields": ["name", ("level", "season"), ("city", "venue"), ("start_date", "end_date"),
                           ("entries_open_at", "entries_deadline"), ("published", "entries_public")]}),
        ("По положению", {"fields": [("team_limit", "max_team_disciplines", "max_team_relays"),
                                     ("antidoping_blocks", "school_required"), "affiliation_mode"]}),
        ("Документы и контакты", {"fields": ["regulations", "schedule_file", "contacts"]}),
    ]
    change_list_template = "admin/competitions/competition/change_list.html"
    change_form_template = "admin/competitions/competition/change_form.html"

    def get_urls(self):
        own = [
            path("import/", self.admin_site.admin_view(self.import_competitions), name="competitions_import"),
            path("import/template.xlsx", self.admin_site.admin_view(self.competitions_template),
                 name="competitions_import_template"),
            path("<int:pk>/program/", self.admin_site.admin_view(self.import_program), name="competitions_program"),
            path("program-template.xlsx", self.admin_site.admin_view(self.program_template),
                 name="competitions_program_template"),
        ]
        return own + super().get_urls()

    @staticmethod
    def _xlsx(content: bytes, name: str) -> HttpResponse:
        response = HttpResponse(content, content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
        response["Content-Disposition"] = f'attachment; filename="{name}"'
        return response

    def competitions_template(self, request):
        return self._xlsx(import_excel.competitions_template(), "meropriyatiya_shablon.xlsx")

    def program_template(self, request):
        names = list(Discipline.objects.values_list("name", flat=True))
        return self._xlsx(import_excel.program_template(names), "programma_shablon.xlsx")

    def import_competitions(self, request):
        """Этап 1: список мероприятий. Совпадение по названию и дате начала обновляет запись."""
        context = {**self.admin_site.each_context(request), "title": "Загрузка мероприятий из Excel",
                   "opts": self.model._meta, "errors": []}
        if request.method == "POST" and request.FILES.get("file"):
            try:
                parsed = import_excel.parse_competitions(request.FILES["file"].read())
            except ValueError as exc:
                context["errors"] = [str(exc)]
            else:
                context["errors"] = parsed.errors
                if not parsed.errors:
                    created = updated = 0
                    tz = timezone.get_current_timezone()
                    with transaction.atomic():
                        for row in parsed.rows:
                            for key in ("entries_open_at", "entries_deadline"):
                                if isinstance(row[key], datetime) and timezone.is_naive(row[key]):
                                    row[key] = row[key].replace(tzinfo=tz)
                            _, new = Competition.objects.update_or_create(
                                name=row.pop("name"), start_date=row.pop("start_date"), defaults=row)
                            created += new
                            updated += not new
                    messages.success(request, f"Мероприятий создано: {created}, обновлено: {updated}. "
                                              "Программу каждого загрузите на его странице (этап 2).")
                    return redirect("admin:competitions_competition_changelist")
        return render(request, "admin/competitions/import.html", {
            **context, "template_url": reverse("admin:competitions_import_template"),
            "hint": "Этап 1. Название, тип, сезон, город, место, даты, приём заявок, принадлежность, лимиты, контакты. "
                    "Если ошибка хотя бы в одной строке, ничего не загружается: исправьте файл и загрузите снова.",
        })

    def import_program(self, request, pk):
        """Этап 2: возрастные группы и программа по дням. Существующие виды обновляются, новые добавляются."""
        competition = get_object_or_404(Competition, pk=pk)
        context = {**self.admin_site.each_context(request), "title": f"Программа: {competition}",
                   "opts": self.model._meta, "errors": [], "original": competition}
        if request.method == "POST" and request.FILES.get("file"):
            names = {}
            for d in Discipline.objects.all():
                names[d.name.lower()] = d.code
                if d.short_name:
                    names.setdefault(d.short_name.lower(), d.code)
            try:
                groups, program = import_excel.parse_program(request.FILES["file"].read(), names)
            except ValueError as exc:
                context["errors"] = [str(exc)]
            else:
                context["errors"] = groups.errors + program.errors
                if not context["errors"]:
                    tz = timezone.get_current_timezone()
                    with transaction.atomic():
                        by_cat = {}
                        for g in groups.rows:
                            by_cat[g["category"]], _ = AgeGroup.objects.update_or_create(
                                competition=competition, category=g["category"],
                                defaults={"birth_year_from": g["birth_year_from"], "birth_year_to": g["birth_year_to"]})
                        codes = {d.code: d for d in Discipline.objects.all()}
                        for row in program.rows:
                            start_at = datetime.combine(row["date"], row["time"], tzinfo=tz) if row["time"] else None
                            CompetitionEvent.objects.update_or_create(
                                competition=competition, discipline=codes[row["discipline"]],
                                age_group=by_cat[row["category"]], sex=row["sex"],
                                defaults={"start_at": start_at, "team_limit": row["team_limit"],
                                          "standard": row["standard"]})
                    messages.success(request, f"Групп: {len(groups.rows)}, видов в программе: {len(program.rows)}.")
                    return redirect("admin:competitions_competition_change", competition.pk)
        return render(request, "admin/competitions/import.html", {
            **context, "template_url": reverse("admin:competitions_program_template"),
            "hint": "Этап 2. Лист «Группы» (группа и годы рождения) и лист «Программа» (дата, время, вид, пол, группа, "
                    "свой лимит и норматив, если есть). Вид выбирается из списка дисциплин.",
        })
