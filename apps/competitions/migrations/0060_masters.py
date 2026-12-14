from django.db import migrations, models


def seed(apps, schema_editor):
    Discipline = apps.get_model("competitions", "Discipline")
    hammer = Discipline.objects.filter(code="hammer").first()
    Discipline.objects.get_or_create(code="weight-throw", defaults=dict(
        name="Метание веса", short_name="вес", group="throw", unit="distance", lynx_code="WT1",
        sort_order=(hammer.sort_order + 1) if hammer else 500))


class Migration(migrations.Migration):
    dependencies = [("competitions", "0059_dyussh_disciplines")]
    operations = [
        migrations.AddField("competition", "masters", models.BooleanField(
            "чемпионат ветеранов (WMA)", default=False,
            help_text="Группы М35-39, Ж40-44 … по возрасту на день старта, коэффициенты WMA 2023, абсолютный результат "
                      "и место в абсолюте, снаряды по группам, командный зачёт ветеранов")),
        migrations.AddField("competition", "masters_min_age", models.PositiveSmallIntegerField(
            "ветераны: с какого возраста в зачёте", default=35,
            help_text="Моложе — вне конкурса (группа М30-34 и младше)")),
        migrations.AddField("competition", "masters_best_men", models.PositiveSmallIntegerField(
            "ветераны: в зачёт лучших результатов мужчин", default=5)),
        migrations.AddField("competition", "masters_best_women", models.PositiveSmallIntegerField(
            "ветераны: в зачёт лучших результатов женщин", default=3)),
        migrations.RunPython(seed, migrations.RunPython.noop),
    ]
