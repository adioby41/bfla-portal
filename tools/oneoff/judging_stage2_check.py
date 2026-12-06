"""Проверка после выкладки этапа 2а: миграция, задача планировщика, ближайшие соревнования. Только чтение.
DRY = True"""

DRY = True

from django.db.migrations.recorder import MigrationRecorder
from django.urls import reverse
from django.utils import timezone

from apps.competitions.models import Competition
from apps.jobs.models import JobRun
from apps.judging.models import CompetitionJudging
from apps.judging.services import staffing

print("Миграция 0005:", MigrationRecorder.Migration.objects.filter(app="judging", name="0005_assignments").exists())
print("Адреса:", reverse("judging:competitions"), reverse("judging:board"))
print("Судейство настроено у соревнований:", CompetitionJudging.objects.count())
print("Последний запуск задачи judging_reply_due:",
      JobRun.objects.filter(name="judging_reply_due").order_by("-pk").values_list("started_at", "ok", "note").first())
today = timezone.localdate()
for c in Competition.objects.filter(is_test=False, start_date__gte=today).order_by("start_date")[:8]:
    s, r = staffing.guess_place(c.city)
    print(f"  {c.start_date:%d.%m.%Y} {c.name[:50]} | {c.city} → {r or 'регион не найден'}")
