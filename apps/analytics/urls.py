from django.urls import path

from . import speed_views, telegram_bot, views

app_name = "analytics"

urlpatterns = [
    path("analytics/", views.analytics, name="index"),
    path("analytics/speed/", speed_views.speed_page, name="speed"),
    path("tg/hook/", telegram_bot.webhook, name="tg_hook"),
]
