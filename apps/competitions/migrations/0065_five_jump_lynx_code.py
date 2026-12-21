from django.db import migrations


def lynx_code(apps, schema_editor):
    """Пятерной прыжок в FieldLynx идёт как горизонтальный прыжок: код LJ1. Без кода в lynx.evt стояла «1»
    и FieldLynx не принимал протокол (Рождественские старты, 21.12.2026)."""
    Discipline = apps.get_model("competitions", "Discipline")
    Discipline.objects.filter(code="five-jump", lynx_code="").update(lynx_code="LJ1")


class Migration(migrations.Migration):
    dependencies = [("competitions", "0064_event_review")]
    operations = [migrations.RunPython(lynx_code, migrations.RunPython.noop)]
