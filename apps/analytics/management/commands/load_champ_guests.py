"""Иностранцы на местах 1–8 финалов чемпионатов Беларуси из разобранных PDF:
python manage.py load_champ_guests champ-foreigners.jsonl [--dry-run]

Строка jsonl: year, indoor, date, code, sex, place, result, value, last, first, affil, source.
Повторная загрузка того же файла протокола заменяет его строки (не дублирует)."""

import json
from datetime import date
from decimal import Decimal

from django.core.management.base import BaseCommand
from django.db import transaction

from apps.analytics.models import ChampionshipGuest
from apps.competitions.models import Discipline


def load(records, dry_run=False) -> dict:
    codes = {d.code: d for d in Discipline.objects.all()}
    rows, skipped = [], 0
    for r in records:
        d = codes.get(r.get("code"))
        place = int(r.get("place") or 0)
        if d is None or not 1 <= place <= 8 or r.get("sex") not in ("M", "F") or not r.get("last"):
            skipped += 1
            continue
        rows.append(ChampionshipGuest(
            year=int(r["year"]), indoor=bool(r.get("indoor")), date=date.fromisoformat(r["date"]) if r.get("date") else None,
            discipline=d, sex=r["sex"], place=place, result=str(r.get("result", ""))[:20],
            value=Decimal(str(r["value"])).quantize(Decimal("0.001")) if r.get("value") not in (None, "") else None,
            last_name=r["last"][:80], first_name=(r.get("first") or "")[:80], affiliation=(r.get("affil") or "")[:80],
            source=(r.get("source") or "")[:200]))
    if not dry_run:
        with transaction.atomic():
            ChampionshipGuest.objects.filter(source__in={x.source for x in rows if x.source}).delete()
            ChampionshipGuest.objects.bulk_create(rows)
        from apps.analytics.services import bump_version

        bump_version()
    return {"записано" if not dry_run else "будет записано": len(rows), "пропущено": skipped}


class Command(BaseCommand):
    help = "Загрузить иностранцев на местах 1–8 финалов чемпионатов Беларуси (jsonl)"

    def add_arguments(self, parser):
        parser.add_argument("path")
        parser.add_argument("--dry-run", action="store_true")

    def handle(self, path, dry_run=False, **options):
        with open(path, encoding="utf-8") as f:
            records = [json.loads(line) for line in f if line.strip()]
        for k, v in load(records, dry_run).items():
            self.stdout.write(f"{k}: {v}")
