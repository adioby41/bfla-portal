from django.db import migrations

from apps.competitions.services.disciplines import initial_disciplines


def seed(apps, schema_editor):
    Discipline = apps.get_model("competitions", "Discipline")
    for item in initial_disciplines():
        code = item.pop("code")
        Discipline.objects.update_or_create(code=code, defaults=item)


class Migration(migrations.Migration):
    dependencies = [("competitions", "0001_initial")]
    operations = [migrations.RunPython(seed, migrations.RunPython.noop)]
