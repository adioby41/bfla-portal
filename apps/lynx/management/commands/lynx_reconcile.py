"""Сверка с сырым потоком Сборщика вручную: python manage.py lynx_reconcile <соревнование> [--day 2026-12-21] [--dry]."""

from datetime import date

from django.core.management.base import BaseCommand
from django.db import transaction

from apps.competitions.models import Competition
from apps.lynx.services import raw_replay


class Command(BaseCommand):
    help = "Дописать в базу попытки FieldLynx и забеги FinishLynx из сырого потока, которых в базе нет"

    def add_arguments(self, parser):
        parser.add_argument("competition", type=int)
        parser.add_argument("--day", default="", help="день файлов, по умолчанию сегодня")
        parser.add_argument("--dry", action="store_true", help="только показать, ничего не записывать")

    def handle(self, *args, **opts):
        comp = Competition.objects.get(pk=opts["competition"])
        day = date.fromisoformat(opts["day"]) if opts["day"] else None
        with transaction.atomic():
            result = raw_replay.reconcile(comp, day)
            self.stdout.write(f"Дописано попыток: {result['attempts']}, забегов: {result['runs']}")
            if opts["dry"]:
                transaction.set_rollback(True)
                self.stdout.write("Пробный прогон: ничего не записано")
