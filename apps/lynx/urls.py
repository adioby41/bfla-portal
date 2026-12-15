from django.urls import path

from . import ingest_views, views

app_name = "lynx"

urlpatterns = [
    path("lynx/monitor/", views.monitor, name="monitor"),
    path("lynx/test-key/", views.test_key, name="test_key"),
    path("lynx/ingest/image/", ingest_views.image, name="ingest_image"),
    path("lynx/ingest/evt/", ingest_views.evt, name="ingest_evt"),
    path("competitions/<int:pk>/lynx/", ingest_views.page, name="ingest"),
    path("competitions/<int:pk>/online/", views.online, name="online"),
    path("competitions/<int:pk>/online/event/<int:event_id>/", views.online_event, name="online_event"),
    path("competitions/<int:pk>/online/photos/", views.upload_photos, name="upload_photos"),
    path("competitions/<int:pk>/online/fouls/", views.upload_fouls, name="upload_fouls"),
    path("lynx/events/<int:event_id>/approve/", views.approve, name="approve"),
    path("lynx/runs/<int:run_id>/approve/", views.approve_run, name="approve_run"),
    path("lynx/heats/<int:heat_id>/photo/", views.upload_heat_photo, name="upload_heat_photo"),
]
