"""Планировщик: раз в 10 минут запускает задачи. Каждый запуск пишется в журнал."""

import logging
from datetime import timedelta

from django.utils import timezone

from ..models import JobRun
from . import outbox

log = logging.getLogger(__name__)

INTERVAL = 600  # секунд


def _judging_reply_due() -> str:
    """Судейство: напоминания о сроке ответа и снятие не ответивших (ТЗ 5.3)."""
    from apps.judging.services.staffing import expire_due
    return expire_due()


def _judging_unconfirmed() -> str:
    """«Стать судьёй»: анкеты, по которым не подтвердили почту, удаляются через несколько дней."""
    from apps.judging.services.registry import drop_unconfirmed
    return drop_unconfirmed()


def _results_protocols() -> str:
    """Итоговые протоколы PDF утверждённых видов: собрать заранее, чтобы зрители скачивали готовый файл."""
    from apps.protocols.services.published import warm_recent
    return warm_recent()


def _judges_docs() -> str:
    """Техпротокол и бланки судей PDF: заготовить заранее, через неделю после старта удалить (Дима 14.12.2026)."""
    from apps.protocols.services.pdf_store import warm
    return warm()


def _rules_search() -> str:
    """«Правила»: тексты для поиска собрать заранее, чтобы первый поиск после выкладки не ждал."""
    from apps.judging.services.rules import warm
    return warm()


# Задачи: имя → функция без аргументов, возвращает короткую строку для журнала.
JOBS = {
    "email_retry": outbox.retry_due,
    "judging_reply_due": _judging_reply_due,
    "judging_unconfirmed": _judging_unconfirmed,
    "results_protocols": _results_protocols,
    "judges_docs": _judges_docs,
    "rules_search": _rules_search,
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
