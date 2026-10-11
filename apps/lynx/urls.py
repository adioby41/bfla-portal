from django.urls import path

from . import views

app_name = "lynx"

urlpatterns = [
    path("lynx/monitor/", views.monitor, name="monitor"),
    path("competitions/<int:pk>/online/", views.online, name="online"),
    path("lynx/events/<int:event_id>/approve/", views.approve, name="approve"),
    path("lynx/runs/<int:run_id>/approve/", views.approve_run, name="approve_run"),
]
