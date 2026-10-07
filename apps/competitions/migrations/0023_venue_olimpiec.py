from django.db import migrations

NAME = "СК «Олимпиец»"


def seed(apps, schema_editor):
    """Манеж «Олимпиец» в Могилёве: прямая 8 дорожек, круг 4. Тестовые соревнования проходят на нём."""
    Venue = apps.get_model("competitions", "Venue")
    Competition = apps.get_model("competitions", "Competition")
    venue, _ = Venue.objects.get_or_create(name=NAME, defaults={
        "city": "Могилев", "kind": "indoor", "lanes": 8, "straight_lanes": 8, "oval_lanes": 4})
    Competition.objects.filter(name__startswith="ТЕСТ", arena__isnull=True).update(arena=venue)


class Migration(migrations.Migration):
    dependencies = [("competitions", "0022_venues")]
    operations = [migrations.RunPython(seed, migrations.RunPython.noop)]
