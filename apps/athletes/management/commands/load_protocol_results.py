"""Результаты из архивных протоколов в карточки: python manage.py load_protocol_results results.jsonl [--dry-run]"""

import json

from django.core.management.base import BaseCommand

from apps.athletes.services.protocol_results import load, rebuild_bests


class Command(BaseCommand):
    help = "Загрузить результаты из разобранных протоколов (jsonl) в карточки спортсменов"

    def add_arguments(self, parser):
        parser.add_argument("path")
        parser.add_argument("--dry-run", action="store_true")
        parser.add_argument("--bests", action="store_true", help="после загрузки пересчитать ЛР и СБ")

    def handle(self, path, dry_run=False, bests=False, **options):
        with open(path, encoding="utf-8") as f:
            records = [json.loads(line) for line in f if line.strip()]
        stats = load(records, dry_run=dry_run)
        self.stdout.write(f"строк: {len(records)}")
        for key, n in stats.most_common():
            self.stdout.write(f"  {key}: {n}")
        if bests and not dry_run:
            for key, n in sorted(rebuild_bests().items()):
                self.stdout.write(f"  {key}: {n}")
        if not dry_run and stats.get("добавлено"):
            # новые протоколы: аналитика пересчитывается сразу, а не ждёт ночи
            from apps.analytics.management.commands.warm_analytics import warm
            from apps.analytics.services import bump_version

            bump_version()
            self.stdout.write("аналитика пересчитывается…")
            warm(lambda line: None)
