from django.urls import path

from . import foreign_views, relay_views, views

app_name = "entries"

urlpatterns = [
    path("entries/", views.my_entries, name="my"),
    path("competitions/<int:competition_id>/enter/", views.start_entry, name="start"),
    path("entries/<int:pk>/", views.builder, name="builder"),
    path("entries/<int:pk>/athletes/", views.athlete_list, name="athletes"),
    path("entries/<int:pk>/pick/<int:athlete_id>/", views.pick, name="pick"),
    path("entries/<int:pk>/rows/add/", views.add_row, name="add_row"),
    path("entries/<int:pk>/rows/<int:row_id>/", views.update_row, name="update_row"),
    path("entries/<int:pk>/rows/<int:row_id>/delete/", views.delete_row, name="delete_row"),
    path("entries/<int:pk>/rows/<int:row_id>/replace/", views.replace_row, name="replace_row"),
    path("entries/<int:pk>/rows/<int:row_id>/replace-options/", views.replace_options, name="replace_options"),
    path("entries/<int:pk>/relays/", relay_views.relays, name="relays"),
    path("entries/<int:pk>/relays/<int:event_id>/save/", relay_views.relay_save, name="relay_save"),
    path("entries/<int:pk>/relays/<int:event_id>/confirm/", relay_views.relay_confirm, name="relay_confirm"),
    path("entries/<int:pk>/relays/<int:event_id>/clear/", relay_views.relay_clear, name="relay_clear"),
    path("competitions/<int:competition_id>/relays/", relay_views.competition_relays, name="competition_relays"),
    path("entries/<int:pk>/confirm/", views.confirm, name="confirm"),
    path("entries/<int:pk>/sent/", views.sent, name="sent"),
    path("entries/<int:pk>/withdraw/", views.withdraw, name="withdraw"),
    path("entries/<int:pk>/export/", views.export_entry, name="export"),
    path("entries/<int:pk>/template.xlsx", views.entry_template, name="template"),
    path("entries/<int:pk>/upload/", views.entry_upload, name="upload"),
    path("competitions/<int:competition_id>/entries/", views.organizer, name="organizer"),
    path("competitions/<int:competition_id>/entries/export/", views.organizer_export, name="organizer_export"),
    path("entries/<int:pk>/final/", views.final_entry, name="final"),
    path("entries/<int:pk>/final/export/", views.final_export, name="final_export"),
    path("entries/<int:pk>/final/pdf/<str:sort>/", views.final_pdf, name="final_pdf"),
    # Иностранные спортсмены: сами подают заявку на сайте, секретарь принимает
    path("competitions/<int:competition_id>/foreign/", foreign_views.apply, name="foreign_apply"),
    path("foreign/<str:token>/", foreign_views.status, name="foreign_status"),
    path("competitions/<int:competition_id>/entries/foreign/", foreign_views.organizer_list, name="foreign_list"),
    path("entries/foreign/<int:pk>/decide/", foreign_views.organizer_decide, name="foreign_decide"),
    path("entries/<int:pk>/status/", views.organizer_entry, name="organizer_entry"),
]
