from django.contrib import admin

from .models import LiveAttempt, LiveState


@admin.register(LiveAttempt)
class LiveAttemptAdmin(admin.ModelAdmin):
    list_display = ["competition", "event_no", "bib", "name", "attempt", "height", "mark", "kind", "cell", "wind", "place",
                    "approved_at"]
    list_filter = ["competition", "event_no"]
    search_fields = ["name", "bib"]


@admin.register(LiveState)
class LiveStateAdmin(admin.ModelAdmin):
    list_display = ["competition", "notebook", "event_no", "bib", "name", "attempt", "timer_seconds", "timer_at"]
