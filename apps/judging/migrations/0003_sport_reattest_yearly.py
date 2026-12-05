"""Решение 05.12.2026: судья по спорту проходит аттестацию раз в год, а не 2 раза."""

from django.db import migrations


def forward(apps, schema_editor):
    apps.get_model("judging", "JudgeCategory").objects.filter(code="sport").update(reattest_months=12)


def backward(apps, schema_editor):
    apps.get_model("judging", "JudgeCategory").objects.filter(code="sport").update(reattest_months=6)


class Migration(migrations.Migration):
    dependencies = [("judging", "0002_seed")]
    operations = [migrations.RunPython(forward, backward)]
