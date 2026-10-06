from django.core.management.base import BaseCommand

from apps.athletes.services.athletes_db import import_athletes
from apps.athletes.services.entries_import import read_entries_sheet


class Command(BaseCommand):
    help = "Импорт спортсменов из листа заявок судейского Excel (.xlsx/.xlsm)"

    def add_arguments(self, parser):
        parser.add_argument("path", help="путь к файлу Excel")
        parser.add_argument("--sheet", default="заявки", help="лист с заявками (по умолчанию «заявки»)")
        parser.add_argument("--dry-run", action="store_true", help="только разобрать файл, в базу не писать")

    def handle(self, path, sheet, dry_run, **options):
        result = read_entries_sheet(path, sheet)
        self.stdout.write(f"В файле спортсменов: {len(result.athletes)}")
        warnings = list(result.warnings)
        if not dry_run:
            stats = import_athletes(result.athletes)
            warnings += stats.warnings
            self.stdout.write(
                self.style.SUCCESS(
                    f"Создано: {stats.created}, дополнено: {stats.updated}, без изменений: {stats.unchanged}"
                )
            )
        for line in warnings:
            self.stdout.write(self.style.WARNING(line))
