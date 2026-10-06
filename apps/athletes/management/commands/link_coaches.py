from django.core.management.base import BaseCommand

from apps.athletes.models import Athlete, Coach
from apps.athletes.services.athletes_db import link_coaches


class Command(BaseCommand):
    help = "Заполняет справочник тренеров из строк «тренеры как в заявке» и привязывает их к спортсменам"

    def handle(self, *args, **options):
        links = sum(link_coaches(a) for a in Athlete.objects.exclude(coaches_text="").select_related("region"))
        self.stdout.write(self.style.SUCCESS(f"Тренеров в справочнике: {Coach.objects.count()}, новых связей: {links}"))
