from django.db import migrations

from apps.accounts.services.regions import INITIAL_REGIONS, REGION_TEAM_NAMES


def seed(apps, schema_editor):
    Region = apps.get_model("accounts", "Region")
    Organization = apps.get_model("accounts", "Organization")
    for order, (name, kind, code) in enumerate(INITIAL_REGIONS, start=1):
        region, _ = Region.objects.update_or_create(
            name=name, defaults={"kind": kind, "lynx_code": code, "sort_order": order * 10}
        )
        Organization.objects.get_or_create(
            name=REGION_TEAM_NAMES[name], defaults={"kind": "region_team", "region": region}
        )


class Migration(migrations.Migration):
    dependencies = [("accounts", "0001_initial")]
    operations = [migrations.RunPython(seed, migrations.RunPython.noop)]
