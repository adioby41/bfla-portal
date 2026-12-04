"""Пробное сообщение в Telegram от сайта (токен не печатается)."""
DRY = True
from django.conf import settings

from apps.analytics import health

token = health._token()
chat = health._chat_id(token) if token else ""
ok = health.send("✅ Проверка связи: сайт portal.bfla.eu будет присылать сюда тревоги и итог дня.") if chat else False
print(f"TGTEST token={'yes' if token else 'no'} chat={'yes' if chat else 'no'} sent={ok}")
