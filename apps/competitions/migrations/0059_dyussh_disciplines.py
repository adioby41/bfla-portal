from django.db import migrations


def seed(apps, schema_editor):
    """Виды спартакиады ДЮСШ: 1500 м с/п (стадион и манеж) и шведская эстафета 600+400+200 м в манеже."""
    Discipline = apps.get_model("competitions", "Discipline")
    base = Discipline.objects.filter(code="steeple-2000").first()
    Discipline.objects.get_or_create(code="steeple-1500", defaults=dict(
        name="1500 м с/п", short_name="1500сп", group="steeple", unit="time", distance_m=1500,
        sort_order=(base.sort_order - 1) if base else 1000))
    base_sh = Discipline.objects.filter(code="steeple-2000-sh").first()
    Discipline.objects.get_or_create(code="steeple-1500-sh", defaults=dict(
        name="1500 м с/п шорт-трек", short_name="1500сп шт", group="steeple", unit="time", distance_m=1500,
        short_track=True, sort_order=(base_sh.sort_order - 1) if base_sh else 1000))
    relay = Discipline.objects.filter(code="relay-mixed-4x400-sh").first()
    Discipline.objects.get_or_create(code="relay-600-400-200-sh", defaults=dict(
        name="Эстафета 600+400+200 м шорт-трек", short_name="600+400+200шт", group="relay", unit="time",
        distance_m=1200, short_track=True, sort_order=(relay.sort_order + 1) if relay else 3100))


class Migration(migrations.Migration):
    dependencies = [("competitions", "0058_school_teams")]
    operations = [migrations.RunPython(seed, migrations.RunPython.noop)]
