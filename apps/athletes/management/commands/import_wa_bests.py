import json
from pathlib import Path

from django.core.management.base import BaseCommand

from apps.athletes.services import wa_bests


class Command(BaseCommand):
    help = "PB и SB национальной команды из файла tools/fetch_national_team.py. Без --apply только отчёт"

    def add_arguments(self, parser):
        parser.add_argument("file")
        parser.add_argument("--apply", action="store_true", help="записать в базу")

    def handle(self, *args, **options):
        rows = json.loads(Path(options["file"]).read_text(encoding="utf-8"))
        items, notes = wa_bests.plan(rows)
        for item in items:
            old = f" (было {item.old})" if item.old else ""
            self.stdout.write(f"{item.action:8} {item.kind} {item.athlete} · {item.discipline.code} · "
                              f"{item.result} {item.on:%d.%m.%Y}{old}")
        for note in notes:
            self.stdout.write(f"-- {note}")
        counts = {a: sum(1 for i in items if i.action == a) for a in ("add", "replace", "keep")}
        self.stdout.write(self.style.SUCCESS(f"К записи: {counts['add']} новых, {counts['replace']} заменить, "
                                             f"{counts['keep']} без изменений"))
        if options["apply"]:
            self.stdout.write(self.style.SUCCESS(f"Записано: {wa_bests.apply(items)}"))
        else:
            self.stdout.write("Отчёт без записи. Для записи добавьте --apply")
