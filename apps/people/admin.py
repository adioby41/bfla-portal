from django.contrib import admin

from .models import Person, PersonLog


@admin.register(Person)
class PersonAdmin(admin.ModelAdmin):
    list_display = ("__str__", "user", "merged_into")
    search_fields = ("last_name", "first_name")
    raw_id_fields = ("user", "merged_into")


@admin.register(PersonLog)
class PersonLogAdmin(admin.ModelAdmin):
    list_display = ("at", "person", "action", "role", "object_id", "auto", "by")
    list_filter = ("action", "auto")
    raw_id_fields = ("person", "other")
