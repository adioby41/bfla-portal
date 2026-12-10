from django.urls import path

from . import views, views_rules, views_staff

app_name = "judging"

urlpatterns = [
    path("judges/", views.home, name="home"),
    path("judges/list/", views.registry_list, name="registry"),
    path("judges/rules/", views_rules.rules_index, name="rules"),
    path("judges/rules/<slug:slug>/", views_rules.rules_doc, name="rules_doc"),
    path("judges/become/", views.become, name="become"),
    path("judges/become/<uidb64>/<token>/", views.confirm, name="confirm"),
    path("judges/me/", views.me, name="me"),
    path("judges/me/search/", views.competition_search, name="search"),
    path("judges/review/", views.review, name="review"),
    path("judges/invite/", views.invite, name="invite"),
    path("judges/board/", views_staff.board, name="board"),
    path("judges/competitions/", views_staff.competitions, name="competitions"),
    path("judges/reports.xlsx", views_staff.reports, name="reports"),
    path("judges/c/<int:pk>/", views_staff.comp, name="comp"),
    path("judges/<int:pk>/", views.card, name="card"),
    path("judges/<int:pk>/decide/", views.decide, name="decide"),
    path("judges/history/<int:pk>/check/", views.check, name="check"),
]
