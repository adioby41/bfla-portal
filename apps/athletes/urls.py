from django.urls import path

from . import views

app_name = "athletes"

urlpatterns = [
    path("athletes/", views.registry, name="registry"),
    path("athletes/<int:pk>/", views.detail, name="detail"),
    path("coaches/", views.coaches, name="coaches"),
    path("coaches/<int:pk>/", views.coach, name="coach"),
]
