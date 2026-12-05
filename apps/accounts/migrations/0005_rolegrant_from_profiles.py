"""Перенос трёх ролей портала из Profile.role в общую таблицу ролей. Profile.role пока остаётся для отката."""

from django.db import migrations


def forward(apps, schema_editor):
    Profile = apps.get_model("accounts", "Profile")
    RoleGrant = apps.get_model("accounts", "RoleGrant")
    rows = []
    for p in Profile.objects.all():
        if p.role == "representative" and not p.organization_id:
            continue
        rows.append(RoleGrant(user_id=p.user_id, role=p.role,
                              organization_id=p.organization_id if p.role == "representative" else None,
                              note="перенесено из портала"))
    RoleGrant.objects.bulk_create(rows, batch_size=1000)


def backward(apps, schema_editor):
    apps.get_model("accounts", "RoleGrant").objects.all().delete()


class Migration(migrations.Migration):
    dependencies = [("accounts", "0004_rolegrant")]
    operations = [migrations.RunPython(forward, backward)]
