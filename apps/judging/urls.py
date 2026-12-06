from django.urls import path

from . import views

app_name = "judging"

urlpatterns = [
    path("judges/", views.home, name="home"),
    path("judges/list/", views.registry_list, name="registry"),
    path("judges/become/", views.become, name="become"),
    path("judges/me/", views.me, name="me"),
    path("judges/me/search/", views.competition_search, name="search"),
    path("judges/review/", views.review, name="review"),
    path("judges/invite/", views.invite, name="invite"),
    path("judges/<int:pk>/", views.card, name="card"),
    path("judges/<int:pk>/decide/", views.decide, name="decide"),
    path("judges/history/<int:pk>/check/", views.check, name="check"),
]
