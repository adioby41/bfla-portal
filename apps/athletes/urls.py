from django.urls import path

from . import change_views, doc_views, new_views, views

app_name = "athletes"

urlpatterns = [
    path("records/", views.records, name="records"),
    path("veterans/", views.veterans, name="veterans"),
    path("athletes/", views.registry, name="registry"),
    path("athletes/<int:pk>/", views.detail, name="detail"),
    path("schools/", views.schools, name="schools"),
    path("schools/<int:pk>/", views.school, name="school"),
    path("coaches/", views.coaches, name="coaches"),
    path("coaches/<int:pk>/", views.coach, name="coach"),
    path("my/athletes/", change_views.my_athletes, name="my"),
    path("my/athletes/add/", new_views.add, name="add"),
    path("my/athletes/upload/", new_views.upload, name="upload"),
    path("my/athletes/template.xlsx", new_views.template, name="add_template"),
    path("federation/new-athletes/<int:pk>/", new_views.decide, name="new_decide"),
    path("my/athletes/<int:pk>/propose/", change_views.propose, name="propose"),
    path("my/athletes/<int:pk>/documents/", doc_views.submit, name="submit_document"),
    path("federation/documents/", doc_views.review_documents, name="review_documents"),
    path("federation/documents/<int:pk>/", doc_views.review_document_decide, name="review_document_decide"),
    path("federation/changes/", change_views.review_list, name="review"),
    path("federation/guests/<int:pk>/", change_views.guest_decide, name="guest_decide"),
    path("federation/guests/bulk/", change_views.guests_bulk, name="guests_bulk"),
    path("federation/coaches/merge/", change_views.merge_coaches, name="merge_coaches"),
    path("federation/athletes/merge/", change_views.merge_athletes, name="merge_athletes"),
    path("federation/changes/<int:pk>/", change_views.review_decide, name="review_decide"),
]
