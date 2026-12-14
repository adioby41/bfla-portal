from django.db import migrations


def seed(apps, schema_editor):
    """Пятерной прыжок («5-ой прыжок» в программах манежных стартов, например «Рождественские старты»)."""
    Discipline = apps.get_model("competitions", "Discipline")
    triple = Discipline.objects.filter(code="triple-jump").first()
    Discipline.objects.get_or_create(code="five-jump", defaults=dict(
        name="Пятерной прыжок", short_name="5-ой", group="jump_h", unit="distance",
        sort_order=(triple.sort_order + 1) if triple else 1000))


class Migration(migrations.Migration):
    dependencies = [("competitions", "0062_competitionevent_combined_times")]
    operations = [migrations.RunPython(seed, migrations.RunPython.noop)]
