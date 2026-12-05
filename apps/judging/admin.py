from django.contrib import admin

from .models import JudgeCategory, Position, Settlement


@admin.register(JudgeCategory)
class JudgeCategoryAdmin(admin.ModelAdmin):
    list_display = ("name", "window_years", "min_competitions", "min_gsk", "reattest_months", "attested_by")


@admin.register(Position)
class PositionAdmin(admin.ModelAdmin):
    list_display = ("group", "name", "gsk", "order", "active")
    list_filter = ("group", "gsk", "active")
    list_editable = ("gsk", "order", "active")


@admin.register(Settlement)
class SettlementAdmin(admin.ModelAdmin):
    list_display = ("name", "kind", "district", "region", "soato", "manual")
    list_filter = ("region", "manual")
    search_fields = ("name", "district")
