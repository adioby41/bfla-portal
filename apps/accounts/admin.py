from django.contrib import admin

from .models import Organization, Region


@admin.register(Region)
class RegionAdmin(admin.ModelAdmin):
    list_display = ["name", "kind", "lynx_code", "sort_order"]
    list_filter = ["kind"]
    list_editable = ["sort_order"]
    search_fields = ["name"]


@admin.register(Organization)
class OrganizationAdmin(admin.ModelAdmin):
    list_display = ["name", "kind", "region", "responsible"]
    list_filter = ["kind", "region"]
    search_fields = ["name"]
    autocomplete_fields = ["region", "responsible"]
