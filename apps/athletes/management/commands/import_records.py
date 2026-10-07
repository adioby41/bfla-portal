import json
from pathlib import Path

from django.core.management.base import BaseCommand

from apps.athletes.services import records


class Command(BaseCommand):
    help = "Рекорды РБ из файла tools/fetch_records.py (docs/sources/records_bfla.json)"

    def add_arguments(self, parser):
        parser.add_argument("file")

    def handle(self, *args, **options):
        rows = json.loads(Path(options["file"]).read_text(encoding="utf-8"))
        created, updated, unmatched = records.import_records(rows)
        self.stdout.write(self.style.SUCCESS(f"Рекордов: создано {created}, обновлено {updated}"))
        if unmatched:
            self.stdout.write("Виды без соответствия (в протоколы не попадают): " + "; ".join(unmatched))
