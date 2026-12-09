# Прогреть всю аналитику (Дима 07.12.2026 «прогрузи всю базу данных»): warm_analytics --bump + вкладка «Сборная» по всем годам.
# Базу не меняет, только кеш.
import time

from django.core.management import call_command

from apps.analytics import progress as pg

DRY = True
call_command("warm_analytics", bump=True)
start = time.monotonic()
years = sorted({y for ys in pg.squads().values() for y in ys})
for y in years:
    for by in ("region", "school", "coach"):
        try:
            pg.national_team(y, by)
        except Exception as exc:  # noqa: BLE001
            print("  ошибка", y, by, exc)
print("Сборная прогрета, годы", years, f"{time.monotonic() - start:.0f} с")
