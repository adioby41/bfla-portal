from django.core.management.base import BaseCommand

from apps.athletes.services.national_titles import rebuild_national_titles


class Command(BaseCommand):
    help = "Медали чемпионатов Беларуси (1–3 места из протоколов) → «Достижения»"

    def handle(self, *args, **options):
        self.stdout.write(f"медалей чемпионатов РБ: {rebuild_national_titles()}")
