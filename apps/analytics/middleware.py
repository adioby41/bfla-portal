"""Замер времени ответа для страницы «Скорость» (apps/analytics/speed.py)."""

import logging
import time

from . import health, speed

log = logging.getLogger(__name__)


class SpeedMiddleware:
    """Засекает, сколько Django готовил ответ, и одним пакетом пишет это в Redis.
    Ошибка записи никогда не ломает сам ответ."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        started = time.perf_counter()
        speed.inflight_enter()
        try:
            response = self.get_response(request)
        finally:
            speed.inflight_leave()
        ms = (time.perf_counter() - started) * 1000
        try:
            match = getattr(request, "resolver_match", None)
            group = speed.group_of(
                match.view_name if match else None, request.path,
                tab=request.GET.get("tab", ""), htmx=request.headers.get("HX-Request") == "true",
            )
            if group and not request.headers.get("X-Speed-Probe"):
                speed.store().record(speed.record_ops(group, ms, response.status_code, request.get_full_path(),
                                                      speed.now()))
        except Exception:  # Redis недоступен и т.п.: замер пропускаем
            log.debug("speed: не записали замер", exc_info=True)
        health.watch_soon()           # раз в минуту: тревога и итог дня в Telegram (если задан токен)
        return response
