"""Контейнер scheduler: python manage.py run_scheduler. С --once делает один проход (для проверки и cron)."""

import time

from django.core.management.base import BaseCommand
from django.db import close_old_connections

from apps.jobs.services import scheduler


class Command(BaseCommand):
    help = "Запускать фоновые задачи раз в 10 минут"

    def add_arguments(self, parser):
        parser.add_argument("--once", action="store_true", help="один проход и выход")

    def handle(self, *args, once=False, **opts):
        while True:
            close_old_connections()
            try:
                for run in scheduler.run_all():
                    self.stdout.write(f"{run.started_at:%d.%m %H:%M} {run.name}: {'ok' if run.ok else 'ошибка'} {run.note}")
            except Exception as exc:  # noqa: BLE001 база ещё не готова (идут миграции) или недоступна: ждём минуту
                if once:
                    raise
                self.stderr.write(f"Планировщик: {exc}")
                time.sleep(60)
                continue
            if once:
                return
            time.sleep(scheduler.INTERVAL)
