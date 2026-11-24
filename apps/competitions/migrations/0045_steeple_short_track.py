from django.db import migrations


def seed(apps, schema_editor):
    """С/п в манеже — отдельные виды (в списке рекордов РБ «с препятствиями (ш/т)»), без очков WA."""
    Discipline = apps.get_model("competitions", "Discipline")
    for m in (2000, 3000):
        base = Discipline.objects.filter(code=f"steeple-{m}").first()
        Discipline.objects.get_or_create(code=f"steeple-{m}-sh", defaults=dict(
            name=f"{m} м с/п шорт-трек", short_name=f"{m}сп шт", group="steeple", unit="time", distance_m=m,
            short_track=True, sort_order=(base.sort_order + 1) if base else 1000))


class Migration(migrations.Migration):
    dependencies = [("competitions", "0044_javelin_old")]
    operations = [migrations.RunPython(seed, migrations.RunPython.noop)]
