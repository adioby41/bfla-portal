"""Собирает очередь «Правки»: похожие, но не связанные карточки людей. Повторный запуск безопасен."""

from django.core.management.base import BaseCommand

from apps.people.services.linking import live, queue_similar


class Command(BaseCommand):
    help = "Найти похожие карточки людей и положить пары в очередь «Правки»"

    def handle(self, *args, **opts):
        added = 0
        for person in live().order_by("pk").iterator(chunk_size=500):
            added += queue_similar(person)
        self.stdout.write(f"Новых пар в «Правках»: {added}")
