from django.urls import path

from .consumers import OnlineConsumer

websocket_urlpatterns = [
    path("ws/online/<int:pk>/", OnlineConsumer.as_asgi()),
]
