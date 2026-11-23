from django.db import migrations


def seed(apps, schema_editor):
    from apps.competitions.services.disciplines import extra_disciplines

    Discipline = apps.get_model("competitions", "Discipline")
    for item in extra_disciplines():
        code = item.pop("code")
        Discipline.objects.get_or_create(code=code, defaults=item)


class Migration(migrations.Migration):
    dependencies = [("competitions", "0042_foreign_entries")]
    operations = [migrations.RunPython(seed, migrations.RunPython.noop)]
