from django.urls import path

from . import change_views, views

app_name = "athletes"

urlpatterns = [
    path("athletes/", views.registry, name="registry"),
    path("athletes/<int:pk>/", views.detail, name="detail"),
    path("coaches/", views.coaches, name="coaches"),
    path("coaches/<int:pk>/", views.coach, name="coach"),
    path("my/athletes/", change_views.my_athletes, name="my"),
    path("my/athletes/<int:pk>/propose/", change_views.propose, name="propose"),
    path("federation/changes/", change_views.review_list, name="review"),
    path("federation/changes/<int:pk>/", change_views.review_decide, name="review_decide"),
]
