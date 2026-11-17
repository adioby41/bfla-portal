from django.db import migrations


def forwards(apps, schema_editor):
    """2000 м шорт-трек (в манеже, первенства юношей): сразу за 2000 м стадиона."""
    Discipline = apps.get_model("competitions", "Discipline")
    base = Discipline.objects.filter(code="run-2000").first()
    Discipline.objects.update_or_create(code="run-2000-sh", defaults=dict(
        name="2000 м шорт-трек", short_name="2000шт", group="run", unit="time", distance_m=2000, short_track=True,
        lynx_code=base.lynx_code if base else "", sort_order=(base.sort_order + 5) if base else 2075))


class Migration(migrations.Migration):
    dependencies = [("competitions", "0039_competition_entries_mode")]
    operations = [migrations.RunPython(forwards, migrations.RunPython.noop)]
