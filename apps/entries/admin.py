from django.contrib import admin

from .models import Entry, EntryRow


class EntryRowInline(admin.TabularInline):
    model = EntryRow
    fk_name = "entry"
    extra = 0
    autocomplete_fields = ["athlete"]
    fields = ["athlete", "event", "participation", "seed_result", "status", "reject_reason", "bib", "replaces"]
    raw_id_fields = ["replaces"]


@admin.register(Entry)
class EntryAdmin(admin.ModelAdmin):
    list_display = ["organization", "competition", "status", "submitted_at"]
    list_filter = ["status", "competition"]
    search_fields = ["organization__name", "competition__name"]
    inlines = [EntryRowInline]
