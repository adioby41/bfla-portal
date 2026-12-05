from django.urls import path

from . import views

app_name = "people"

urlpatterns = [
    path("federation/people/", views.people, name="people"),
    path("federation/people/match/<int:pk>/", views.decide, name="decide"),
    path("federation/people/<int:pk>/undo/", views.undo, name="undo"),
]
