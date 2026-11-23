from django.core.management.base import BaseCommand

from apps.analytics.mart import build


class Command(BaseCommand):
    help = "Витрина аналитики (спортсмен × сезон, вид × сезон): запускать после загрузки протоколов"

    def handle(self, *args, **options):
        self.stdout.write(str(build()))
