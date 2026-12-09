"""Места ЧРБ из протоколов, чьих спортсменов нет в базе (сверка 09.12.2026): повторно грузит тот же файл, без дублей.
Добавляются к 0006; повторный запуск не дублирует (сначала удаляется та же клетка того же человека)."""

import json
from datetime import date
from decimal import Decimal
from pathlib import Path

from django.db import migrations

DATA = Path(__file__).resolve().parent.parent / "data" / "champ_guests_latin.jsonl"


def forwards(apps, schema_editor):
    Guest = apps.get_model("analytics", "ChampionshipGuest")
    codes = {d.code: d for d in apps.get_model("competitions", "Discipline").objects.all()}
    for line in DATA.read_text(encoding="utf-8").splitlines():
        r = json.loads(line)
        d = codes.get(r["code"])
        if d is None:
            continue
        key = dict(year=r["year"], indoor=r["indoor"], discipline=d, sex=r["sex"], place=r["place"], last_name=r["last"])
        Guest.objects.filter(**key).delete()
        Guest.objects.create(**key, date=date.fromisoformat(r["date"]), result=r["result"],
                             value=Decimal(str(r["value"])).quantize(Decimal("0.001")), first_name=r["first"],
                             affiliation=r["affil"], source=r["source"])


class Migration(migrations.Migration):
    dependencies = [("analytics", "0007_load_champ_guests_latin")]
    operations = [migrations.RunPython(forwards, migrations.RunPython.noop)]
