from django.contrib import admin

from .models import Entry, EntryRow


class EntryRowInline(admin.TabularInline):
    model = EntryRow
    fk_name = "entry"
    extra = 0
    autocomplete_fields = ["athlete"]
    fields = ["athlete", "event", "participation", "seed_result", "status", "reject_reason", "bib", "replaces"]
    raw_id_fields = ["replaces"]

    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        # В строке заявки только виды этого соревнования
        if db_field.name == "event" and request.resolver_match.kwargs.get("object_id"):
            from apps.competitions.models import CompetitionEvent

            entry = Entry.objects.filter(pk=request.resolver_match.kwargs["object_id"]).first()
            if entry:
                kwargs["queryset"] = CompetitionEvent.objects.filter(competition_id=entry.competition_id).select_related(
                    "discipline", "age_group")
        return super().formfield_for_foreignkey(db_field, request, **kwargs)

    def get_queryset(self, request):
        return super().get_queryset(request).select_related("athlete", "event__discipline", "event__age_group")


@admin.register(Entry)
class EntryAdmin(admin.ModelAdmin):
    list_display = ["organization", "competition", "status", "submitted_at"]
    list_filter = ["status", "competition"]
    search_fields = ["organization__name", "competition__name"]
    inlines = [EntryRowInline]
