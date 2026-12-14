"""Проверка после выкладки правок 06.12 (уровни, типы, WARECS, файлы категории). Только чтение.
DRY = True"""

DRY = True

from collections import Counter

from django.db.migrations.recorder import MigrationRecorder

from apps.judging.models import CategoryAward, CompetitionJudging, Judge, JudgeCategory, Kind, Level, PastCompetition

print("Миграция 0007:", MigrationRecorder.Migration.objects.filter(app="judging", name="0007_levels_warecs_files").exists())
print("Уровни:", [l for _, l in Level.choices])
print("Типы:", [k for _, k in Kind.choices])
print("Уровни у старых стартов книжек:", dict(Counter(PastCompetition.objects.values_list("level", flat=True))))
print("Уровни у соревнований с судейством:", dict(Counter(CompetitionJudging.objects.values_list("level", flat=True))))
print("Категории «в каждые 12 месяцев»:", list(JudgeCategory.objects.filter(every_12_months=True).values_list("short", flat=True)))
print("Судей:", Judge.objects.count(), "с WARECS:", Judge.objects.exclude(warecs_at=None).count(),
      "категорий с файлом:", CategoryAward.objects.exclude(file="").count())
