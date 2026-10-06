from django.contrib import admin

from .models import Discipline


@admin.register(Discipline)
class DisciplineAdmin(admin.ModelAdmin):
    list_display = ["name", "short_name", "group", "unit", "sex", "indoor", "outdoor", "lynx_code", "sort_order"]
    list_filter = ["group", "unit", "sex", "indoor", "outdoor"]
    list_editable = ["sort_order"]
    search_fields = ["name", "short_name", "code"]
    prepopulated_fields = {"code": ["name"]}
