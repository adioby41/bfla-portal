"""После выкладки этапа 0: миграции применились? Только чтение, только цифры."""

DRY = True

from django.core.management import call_command

from apps.accounts.models import RoleGrant
from apps.jobs.models import JobRun
from apps.judging.models import JudgeCategory, Position

call_command("people_report")
print(f"Ролей в общей таблице: {RoleGrant.objects.filter(revoked_at__isnull=True).count()}")
print(f"Категорий: {JudgeCategory.objects.count()}, должностей: {Position.objects.count()}")
print(f"Запусков планировщика: {JobRun.objects.count()}, последний: {JobRun.objects.first()}")
