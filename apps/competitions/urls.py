from django.urls import path

from . import manage_views, team_views, views

app_name = "competitions"

urlpatterns = [
    path("", views.home, name="home"),
    path("competitions/<int:pk>/", views.detail, name="detail"),
    path("competitions/<int:pk>/events/<int:event_id>/", views.event_page, name="event"),
    path("competitions/<int:pk>/teams/", team_views.teams, name="teams"),
    path("competitions/<int:pk>/timetable/", views.timetable, name="timetable"),
    # Кабинет организатора
    path("manage/", manage_views.manage, name="manage"),
    path("manage/template.xlsx", manage_views.competitions_template, name="manage_template"),
    path("manage/venues/", manage_views.venues, name="manage_venues"),
    path("manage/venues/<int:pk>/", manage_views.venues, name="manage_venue"),
    path("manage/new/", manage_views.edit, name="manage_new"),
    path("manage/<int:pk>/", manage_views.edit, name="manage_edit"),
    path("manage/<int:pk>/delete/", manage_views.delete, name="manage_delete"),
    path("manage/<int:pk>/regulation/", manage_views.regulation, name="regulation"),
    path("manage/<int:pk>/callroom/", manage_views.callroom_edit, name="callroom_edit"),
    path("competitions/<int:pk>/callroom.pdf", views.callroom_pdf, name="callroom_pdf"),
    path("manage/<int:pk>/program/", manage_views.program, name="manage_program"),
    path("manage/<int:pk>/program/template.xlsx", manage_views.program_template, name="manage_program_template"),
    path("manage/<int:pk>/program/events/<int:event_id>/rounds/<str:dest>/delete/", manage_views.delete_round,
         name="manage_delete_round"),
    path("manage/<int:pk>/program/events/<int:event_id>/delete/", manage_views.delete_event,
         name="manage_delete_event"),
    path("manage/<int:pk>/program/groups/<int:group_id>/delete/", manage_views.delete_group,
         name="manage_delete_group"),
]
