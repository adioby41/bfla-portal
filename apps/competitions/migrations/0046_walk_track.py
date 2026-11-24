from django.db import migrations

TRACK = [(2000, "Ходьба 2000 м"), (3000, "Ходьба 3000 м"), (5000, "Ходьба 5000 м"), (10000, "Ходьба 10 000 м"),
         (20000, "Ходьба 20 000 м")]


def seed(apps, schema_editor):
    """Ходьба: метры — стадион (новые виды walk-3000…), километры — шоссе (walk-3km…, «(шоссе)» в названии);
    манеж 10 000 м — walk-10000-sh. Как в списке рекордов РБ: «10000м» и «10км» — разные рекорды."""
    Discipline = apps.get_model("competitions", "Discipline")
    for m, name in TRACK:
        road = Discipline.objects.filter(code=f"walk-{m // 1000}km").first()
        Discipline.objects.get_or_create(code=f"walk-{m}", defaults=dict(
            name=name, short_name=f"{m}м_сх", group="walk", unit="time", distance_m=m,
            sort_order=(road.sort_order - 1) if road else 240))
        if road and "шоссе" not in road.name:
            road.name = f"{road.name} (шоссе)"
            road.save(update_fields=["name"])
    sh = Discipline.objects.filter(code="walk-5000-sh").first()
    Discipline.objects.get_or_create(code="walk-10000-sh", defaults=dict(
        name="Ходьба 10 000 м шорт-трек", short_name="10000м_сх шт", group="walk", unit="time", distance_m=10000,
        short_track=True, sort_order=(sh.sort_order + 1) if sh else 250))


class Migration(migrations.Migration):
    dependencies = [("competitions", "0045_steeple_short_track")]
    operations = [migrations.RunPython(seed, migrations.RunPython.noop)]
