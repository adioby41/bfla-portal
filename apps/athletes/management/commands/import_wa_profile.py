"""Профиль World Athletics в карточку: python manage.py import_wa_profile <файл.json> <id спортсмена>"""

import json

from django.core.management.base import BaseCommand

from apps.athletes.models import Athlete
from apps.athletes.services.wa_profile import import_profile


class Command(BaseCommand):
    help = "Достижения, результаты и сверка из профиля World Athletics (файл tools/fetch_wa_profile.py)"

    def add_arguments(self, parser):
        parser.add_argument("file")
        parser.add_argument("athlete", type=int)

    def handle(self, file, athlete, **options):
        a = Athlete.objects.get(pk=athlete)
        report = import_profile(a, json.load(open(file, encoding="utf-8")))
        self.stdout.write(f"{a.full_name}: " + ", ".join(f"{k} {v}" for k, v in report.stats.items()))
        for what, ours, theirs in report.differences:
            self.stdout.write(f"  расхождение — {what}: {ours} / {theirs}")
