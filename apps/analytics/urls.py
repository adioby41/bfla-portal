from django.urls import path

from . import speed_views, views

app_name = "analytics"

urlpatterns = [
    path("analytics/", views.analytics, name="index"),
    path("analytics/speed/", speed_views.speed_page, name="speed"),
]
