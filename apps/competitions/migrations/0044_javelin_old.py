from django.db import migrations


def seed(apps, schema_editor):
    """Копьё старого образца (женщины до 1999, мужчины до 1986): отдельный вид, как «Javelin Throw (old)» в WA — без очков."""
    Discipline = apps.get_model("competitions", "Discipline")
    jav = Discipline.objects.filter(code="javelin").first()
    Discipline.objects.get_or_create(code="javelin-old", defaults=dict(
        name="Метание копья (старое)", short_name="копье стар.", group="throw", unit="distance",
        sort_order=(jav.sort_order + 1) if jav else 1000))


class Migration(migrations.Migration):
    dependencies = [("competitions", "0043_extra_disciplines")]
    operations = [migrations.RunPython(seed, migrations.RunPython.noop)]
