from django.contrib import admin

from .models import ChampionshipGuest, QualifyingStandard


@admin.register(QualifyingStandard)
class QualifyingStandardAdmin(admin.ModelAdmin):
    list_display = ("name", "discipline", "sex", "group", "result", "final_result", "season", "starts", "window_to")
    list_filter = ("name", "sex", "group", "season")


@admin.register(ChampionshipGuest)
class ChampionshipGuestAdmin(admin.ModelAdmin):
    list_display = ("year", "indoor", "discipline", "sex", "place", "result", "last_name", "first_name", "affiliation")
    list_filter = ("indoor", "sex", "year")
    search_fields = ("last_name", "affiliation")
