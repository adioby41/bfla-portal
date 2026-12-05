"""Планировщик: раз в 10 минут запускает задачи. Каждый запуск пишется в журнал."""

import logging
from datetime import timedelta

from django.utils import timezone

from ..models import JobRun
from . import outbox

log = logging.getLogger(__name__)

INTERVAL = 600  # секунд

# Задачи: имя → функция без аргументов, возвращает короткую строку для журнала.
# Дальше сюда добавятся напоминания о сроке ответа судей и снятие назначений.
JOBS = {
    "email_retry": outbox.retry_due,
}


def run_all() -> list[JobRun]:
    runs = []
    for name, fn in JOBS.items():
        run = JobRun.objects.create(name=name, started_at=timezone.now())
        try:
            run.note = (fn() or "")[:2000]
            run.ok = True
        except Exception as exc:  # noqa: BLE001 одна сломанная задача не должна останавливать остальные
            log.exception("Задача %s упала", name)
            run.note = f"{type(exc).__name__}: {exc}"[:2000]
        run.finished_at = timezone.now()
        run.save()
        runs.append(run)
    # Журнал за 30 дней достаточно
    JobRun.objects.filter(started_at__lt=timezone.now() - timedelta(days=30)).delete()
    return runs
