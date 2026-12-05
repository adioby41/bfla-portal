"""Категории по Положению № 14 и должности из приложения А ТЗ."""

from django.db import migrations

CATEGORIES = [
    # code, name, short, window, min, republic_only, official_only, every_12, gsk, gsk_kinds, seminar_yearly,
    # reattest_months, attested_by, awarded_by
    ("sport", "Судья по спорту", "СпС", 1, 2, False, False, False, 0, [], False, 6, "reg_chair", "region"),
    ("first", "Судья по спорту первой категории", "1К", 2, 6, False, True, True, 0, [], True, 12, "reg_chair",
     "region"),
    ("national", "Судья по спорту национальной категории", "НК", 3, 12, True, True, False, 6, [], True, 24,
     "rks_chair", "ministry"),
    ("higher", "Судья по спорту высшей национальной категории", "ВНК", 5, 25, True, True, False, 10,
     ["championship", "youth", "cup"], True, 48, "rks_chair", "ministry"),
]

POSITIONS = [
    ("Руководство соревнованиями", [("Главный судья", True), ("Заместитель главного судьи", True),
                                    ("Главный секретарь", True), ("Заместитель главного секретаря", True),
                                    ("Директор соревнований", True), ("Технический делегат", False)]),
    ("Секретариат", ["Судья"]),
    ("Post event / Mixed zone", ["Рефери", "Судья"]),
    ("Прыжок в высоту, прыжок с шестом", ["Рефери", "Старший судья", "Секретарь", "Судья на часах / табло",
                                          "Подъём планки"]),
    ("Метание молота, копья", ["Рефери", "Старший судья", "Секретарь", "Измерения", "Часы / табло",
                               "Возврат снарядов"]),
    ("Толкание ядра, метание диска", ["Рефери", "Старший судья", "Секретарь", "Измерения", "Часы / табло",
                                      "Возврат снарядов"]),
    ("Прыжок в длину, тройной", ["Рефери", "Старший судья", "Секретарь", "Заступ, видео", "Часы / табло",
                                 "Измерения", "Загребающий"]),
    ("Беговые виды, спортивная ходьба", ["Рефери", "Стартер", "Возврат спортсменов (отзывающий стартер)",
                                         "Судья при участниках", "Судья по дистанции",
                                         "Судья по стилю спортивной ходьбы", "Судья на приходе", "Счётчик кругов",
                                         "Судья фотофиниша", "Судья-хронометрист"]),
    ("Многоборья", ["Рефери 7-борья / 8-борья", "Рефери 10-борья"]),
    ("Call Room", ["Судья"]),
    ("Комментаторы", ["Судья"]),
]


def seed(apps, schema_editor):
    Cat = apps.get_model("judging", "JudgeCategory")
    Pos = apps.get_model("judging", "Position")
    for order, row in enumerate(CATEGORIES, start=1):
        (code, name, short, window, n, rep, off, e12, gsk, kinds, yearly, reattest, by, award) = row
        Cat.objects.update_or_create(code=code, defaults=dict(
            name=name, short=short, order=order, window_years=window, min_competitions=n, republic_only=rep,
            official_only=off, every_12_months=e12, min_gsk=gsk, gsk_kinds=kinds, seminar_required=True,
            seminar_yearly=yearly, reattest_months=reattest, attested_by=by, awarded_by=award))
    order = 0
    for group, items in POSITIONS:
        for item in items:
            name, gsk = item if isinstance(item, tuple) else (item, False)
            order += 10
            Pos.objects.update_or_create(group=group, name=name, defaults={"gsk": gsk, "order": order})


class Migration(migrations.Migration):
    dependencies = [("judging", "0001_initial")]
    operations = [migrations.RunPython(seed, migrations.RunPython.noop)]
