import json

from django.core.management.base import BaseCommand

from apps.athletes.services.archive_competitions import build


class Command(BaseCommand):
    help = "Справочник архивных соревнований: уровень, город, зал/стадион, сила старта; привязка результатов"

    def add_arguments(self, parser):
        parser.add_argument("headers", nargs="?", help="JSON {файл: {city, indoor}} из шапок протоколов")

    def handle(self, *args, headers=None, **options):
        data = json.load(open(headers, encoding="utf-8")) if headers else None
        self.stdout.write(str(build(data)))
