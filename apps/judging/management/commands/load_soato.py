"""Загрузка населённых пунктов из файла СОАТО Белстата (CSV или XLSX: код, название[, вид]).
Повторный запуск обновляет записи по коду и не трогает пункты, добавленные вручную."""

import csv
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from apps.accounts.models import Region
from apps.judging.models import Settlement
from apps.judging.services.soato import parse


def read_rows(path: Path):
    if path.suffix.lower() in (".xlsx", ".xlsm"):
        from openpyxl import load_workbook
        ws = load_workbook(path, read_only=True, data_only=True).active
        return [tuple(r) for r in ws.iter_rows(values_only=True)]
    text = path.read_bytes()
    for enc in ("utf-8-sig", "cp1251"):
        try:
            decoded = text.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    first = decoded.split("\n", 1)[0]
    delimiter = max(";\t,", key=first.count)
    return list(csv.reader(decoded.splitlines(), delimiter=delimiter))


class Command(BaseCommand):
    help = "Загрузить справочник населённых пунктов из файла СОАТО"

    def add_arguments(self, parser):
        parser.add_argument("path")

    def handle(self, path, **opts):
        p = Path(path)
        if not p.exists():
            raise CommandError(f"Нет файла {p}")
        places = parse(read_rows(p))
        regions = {r.name: r for r in Region.objects.all()}
        created = updated = 0
        with transaction.atomic():
            for pl in places:
                region = regions.get(pl.region)
                if region is None:
                    continue
                _, new = Settlement.objects.update_or_create(soato=pl.code, defaults={
                    "name": pl.name, "kind": pl.kind, "district": pl.district, "region": region})
                created += new
                updated += not new
        self.stdout.write(f"Населённых пунктов: новых {created}, обновлено {updated}")
