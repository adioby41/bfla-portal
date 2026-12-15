"""Решение 15.12.2026: по Положению № 14 у национальной и высшей категорий порог за всё окно (12 за 3 года,
25 за 5 лет), а не ежегодно. Ежегодный порог только у первой категории."""

from django.db import migrations


def forward(apps, schema_editor):
    apps.get_model("judging", "JudgeCategory").objects.filter(code__in=("national", "higher")).update(
        every_12_months=False)


def backward(apps, schema_editor):
    apps.get_model("judging", "JudgeCategory").objects.filter(code__in=("national", "higher")).update(
        every_12_months=True)


class Migration(migrations.Migration):
    dependencies = [("judging", "0007_levels_warecs_files")]
    operations = [migrations.RunPython(forward, backward)]
