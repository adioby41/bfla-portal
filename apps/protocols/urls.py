from django.urls import path
from django.views.generic import RedirectView

from . import views

app_name = "protocols"

urlpatterns = [
    path("competitions/<int:competition_id>/protocols/<int:event_id>.pdf", views.public_event_protocol,
         name="public_event_protocol"),
    path("competitions/<int:competition_id>/protocols/all.pdf", views.public_collection, name="public_collection"),
    path("competitions/<int:competition_id>/start/<int:event_id>.pdf", views.public_event_start, name="public_event_start"),
    path("competitions/<int:competition_id>/start/all.pdf", views.public_start_collection, name="public_start_collection"),
    path("competitions/<int:competition_id>/start/", views.start_overview, name="start"),
    path("competitions/<int:competition_id>/results/", views.results_overview, name="results_overview"),
    path("competitions/<int:competition_id>/results/confirm-all/", views.confirm_all_results, name="confirm_all"),
    path("results/event/<int:event_id>/confirm/", views.confirm_results, name="confirm"),
    path("competitions/<int:competition_id>/results/lif/", views.upload_lif, name="upload_lif"),
    path("competitions/<int:competition_id>/start/build/", views.build, name="build"),
    path("competitions/<int:competition_id>/start/publish/", views.publish_start, name="publish_start"),
    path("competitions/<int:competition_id>/start/lynx.evt", views.lynx_evt, name="lynx_evt"),
    path("competitions/<int:competition_id>/start/pdf/", views.competition_pdf, name="competition_pdf"),
    path("competitions/<int:competition_id>/results/pdf/", views.competition_results_pdf, name="competition_results_pdf"),
    path("start/event/<int:event_id>/results/pdf/", views.event_results_pdf, name="event_results_pdf"),
    path("competitions/<int:competition_id>/tech/pdf/", views.competition_tech_pdf, name="competition_tech_pdf"),
    path("competitions/<int:competition_id>/forms/pdf/", views.judge_forms_pdf, name="judge_forms_pdf"),
    path("competitions/<int:competition_id>/print/", views.print_center, name="print"),
    path("start/event/<int:event_id>/tech/pdf/", views.event_tech_pdf, name="event_tech_pdf"),
    path("results/event/<int:event_id>/", views.event_results, name="results"),
    path("results/event/<int:event_id>/combined/", views.combined_results, name="combined"),
    # старый адрес ввода результатов
    path("start/event/<int:event_id>/results/", RedirectView.as_view(pattern_name="protocols:results", permanent=True)),
    path("start/event/<int:event_id>/", views.event_start, name="event"),
    path("results/event/<int:event_id>/next-round/", views.next_round, name="next_round"),
    path("results/event/<int:event_id>/drop-round/", views.drop_round, name="drop_round"),
    path("start/event/<int:event_id>/heights/", views.set_heights, name="set_heights"),
    path("results/event/<int:event_id>/build-by-rules/", views.build_by_rules, name="build_by_rules"),
    path("start/event/<int:event_id>/advance/", views.set_advance, name="set_advance"),
    path("start/event/<int:event_id>/rounds/", views.toggle_rounds, name="toggle_rounds"),
    path("start/event/<int:event_id>/joint/", views.set_joint, name="set_joint"),
    path("start/event/<int:event_id>/redraw/", views.redraw_event, name="redraw"),
    path("start/event/<int:event_id>/start-mode/", views.set_start_mode, name="set_start_mode"),
    path("start/event/<int:event_id>/move/", views.move_entries, name="move"),
    path("start/event/<int:event_id>/pdf/", views.event_pdf, name="event_pdf"),
]
