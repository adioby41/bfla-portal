"""Подключить кнопки бота: вебхук на /tg/hook/ и меню команд. Без токена ничего не делает."""

from django.core.management.base import BaseCommand

from apps.analytics import telegram_bot


class Command(BaseCommand):
    help = "Вебхук и кнопки Telegram-бота уведомлений"

    def handle(self, *args, **opts):
        res = telegram_bot.setup()
        self.stdout.write(f"telegram: {res}")
