from django.contrib import admin

from django.contrib.auth import get_user_model
from django.contrib.auth.admin import UserAdmin

from .models import Organization, Profile, Region, RoleGrant, TwoFactor

User = get_user_model()


class ProfileInline(admin.StackedInline):
    model = Profile
    can_delete = False
    autocomplete_fields = ["organization"]


admin.site.unregister(User)


@admin.register(User)
class UserWithProfileAdmin(UserAdmin):
    inlines = [ProfileInline]
    list_display = ["username", "first_name", "last_name", "email", "is_staff"]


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


@admin.register(RoleGrant)
class RoleGrantAdmin(admin.ModelAdmin):
    list_display = ("user", "role", "region", "organization", "competition", "valid_from", "valid_to", "revoked_at")
    list_filter = ("role", "region")
    search_fields = ("user__username", "user__last_name", "user__email")
    raw_id_fields = ("user", "competition", "granted_by", "revoked_by")


@admin.register(TwoFactor)
class TwoFactorAdmin(admin.ModelAdmin):
    """Потерял телефон и запасные коды: удалите запись, человек настроит код заново."""
    list_display = ("user", "confirmed_at")
    search_fields = ("user__username", "user__email")
    fields = ("user", "confirmed_at")
    readonly_fields = ("user", "confirmed_at")

    def has_add_permission(self, request):
        return False
