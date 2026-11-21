"""Основные виды спортсменов по лучшим очкам WA: python manage.py set_main_disciplines"""

from django.core.management.base import BaseCommand

from apps.athletes.models import Athlete
from apps.athletes.services.wa_points import update_main_disciplines


class Command(BaseCommand):
    help = "Проставить основные виды по лучшим очкам WA (1–3 вида)"

    def handle(self, **options):
        athletes = (Athlete.objects.exclude(status=Athlete.Status.GUEST).filter(personalbests__isnull=False).distinct()
                    .prefetch_related("main_disciplines", "personalbests__discipline"))
        for key, n in sorted(update_main_disciplines(athletes).items()):
            self.stdout.write(f"  {key}: {n}")
