import os

from channels.routing import ProtocolTypeRouter, URLRouter
from channels.security.websocket import AllowedHostsOriginValidator
from django.core.asgi import get_asgi_application

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")

django_asgi_app = get_asgi_application()

from apps.live.routing import websocket_urlpatterns  # noqa: E402  (после инициализации Django)
from apps.lynx.consumers import IngestConsumer  # noqa: E402

browser_ws = AllowedHostsOriginValidator(URLRouter(websocket_urlpatterns))
ingest_ws = IngestConsumer.as_asgi()
INGEST_PATH = "/ws/lynx-ingest/"


async def websocket(scope, receive, send):
    """Сборщик LIMIT не браузер и заголовок Origin не шлёт: его путь идёт мимо проверки Origin, вход по ключу
    в заголовке Authorization (браузер такой заголовок в WebSocket поставить не может)."""
    if scope.get("path") == INGEST_PATH:
        return await ingest_ws(scope, receive, send)
    return await browser_ws(scope, receive, send)


application = ProtocolTypeRouter({
    "http": django_asgi_app,
    "websocket": websocket,
})
