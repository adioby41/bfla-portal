from django.contrib import admin

from .models import JobRun, OutboxEmail


@admin.register(OutboxEmail)
class OutboxEmailAdmin(admin.ModelAdmin):
    list_display = ("subject", "created_at", "attempts", "sent_at", "failed")
    list_filter = ("failed",)
    readonly_fields = [f.name for f in OutboxEmail._meta.fields]


@admin.register(JobRun)
class JobRunAdmin(admin.ModelAdmin):
    list_display = ("name", "started_at", "finished_at", "ok", "note")
    list_filter = ("name", "ok")
