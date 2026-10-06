from django.contrib import admin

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
