from django.urls import path

from . import manage_views, operator_views

app_name = "live"

urlpatterns = [
    # Операторы ввода (судьи и волонтёры на секторах): вход по PIN, ввод с телефона
    path("op/<int:pk>/", operator_views.home, name="op_home"),
    path("op/<int:pk>/login/", operator_views.login, name="op_login"),
    path("op/<int:pk>/logout/", operator_views.logout, name="op_logout"),
    path("op/<int:pk>/pins/", operator_views.pins, name="op_pins"),
    path("op/<int:pk>/pins/<int:op_id>/", operator_views.pin_action, name="op_pin_action"),
    path("op/<int:pk>/event/<int:event_id>/", operator_views.event_page, name="op_event"),
    path("op/<int:pk>/event/<int:event_id>/heat/<int:heat_id>/", operator_views.save_heat, name="op_save_heat"),
    path("op/<int:pk>/event/<int:event_id>/item/<int:item_id>/", operator_views.save_item, name="op_save_item"),
    path("op/<int:pk>/event/<int:event_id>/heights/", operator_views.heights, name="op_heights"),
    path("op/<int:pk>/event/<int:event_id>/final/", operator_views.final_draft, name="op_final"),
    # Секретарь: участники соревнования без заявок и операторы
    path("manage/<int:pk>/participants/", manage_views.participants, name="participants"),
    path("manage/<int:pk>/participants/template.xlsx", manage_views.template, name="participants_template"),
    path("manage/<int:pk>/participants/<int:row_id>/remove/", manage_views.remove_row, name="participants_remove"),
    path("manage/<int:pk>/operators/", manage_views.operators, name="operators"),
    path("manage/<int:pk>/operators/<int:op_id>/", manage_views.operator_action, name="operator_action"),
]
