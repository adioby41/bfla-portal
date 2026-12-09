from django.contrib import admin

from .models import QualifyingStandard


@admin.register(QualifyingStandard)
class QualifyingStandardAdmin(admin.ModelAdmin):
    list_display = ("name", "discipline", "sex", "group", "result", "final_result", "season", "starts", "window_to")
    list_filter = ("name", "sex", "group", "season")
