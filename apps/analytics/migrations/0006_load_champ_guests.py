"""Места 1–8 чемпионатов РБ, которых нет в базе (иностранцы и не найденные в базе), из протоколов папки
«РАЗДЕЛ РЕЗУЛЬТАТЫ» (разбор 09.12.2026). Загружаются один раз при выкладке; повтор — load_champ_guests."""

import json
from datetime import date
from decimal import Decimal
from pathlib import Path

from django.db import migrations

DATA = Path(__file__).resolve().parent.parent / "data" / "champ_guests.jsonl"


def forwards(apps, schema_editor):
    Guest = apps.get_model("analytics", "ChampionshipGuest")
    Discipline = apps.get_model("competitions", "Discipline")
    codes = {d.code: d for d in Discipline.objects.all()}
    rows = []
    for line in DATA.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        r = json.loads(line)
        d = codes.get(r.get("code"))
        if d is None or r.get("value") in (None, ""):
            continue
        rows.append(Guest(
            year=int(r["year"]), indoor=bool(r.get("indoor")),
            date=date.fromisoformat(r["date"]) if r.get("date") else None,
            discipline=d, sex=r["sex"], place=int(r["place"]), result=str(r.get("result", ""))[:20],
            value=Decimal(str(r["value"])).quantize(Decimal("0.001")),
            last_name=r["last"][:80], first_name=(r.get("first") or "")[:80],
            affiliation=(r.get("affil") or "")[:80], source=(r.get("source") or "")[:200]))
    Guest.objects.filter(source__in={x.source for x in rows}).delete()
    Guest.objects.bulk_create(rows)


class Migration(migrations.Migration):
    dependencies = [("analytics", "0005_championship_guest"), ("competitions", "0009_short_track_data")]
    operations = [migrations.RunPython(forwards, migrations.RunPython.noop)]
