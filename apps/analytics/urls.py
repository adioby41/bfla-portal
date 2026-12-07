from django.urls import path

from . import progress_views, speed_views, telegram_bot, views

app_name = "analytics"

urlpatterns = [
    path("analytics/", views.analytics, name="index"),
    path("analytics/progress/", progress_views.page, name="progress"),
    path("analytics/progress/export.csv", progress_views.export, name="progress_export"),
    path("analytics/speed/", speed_views.speed_page, name="speed"),
    path("tg/hook/", telegram_bot.webhook, name="tg_hook"),
]
