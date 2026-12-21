"""Когда в шапке сайта и на странице соревнования видна кнопка «Онлайн».

Правило (Дима, 05.12.2026): кнопка появляется за 30 минут до начала первого вида дня и исчезает через 5 минут
после окончания последнего. Начало и конец берутся из технического расписания (с правками длительности
секретарём). Если день затянулся и Lynx ещё присылает результаты после расчётного конца, конец сдвигается на
время последних данных из Lynx (но не дальше чем на 3 часа после расчётного конца).

Если на сегодня у видов нет времени старта, расписания нет: кнопка горит весь день, как раньше."""

from __future__ import annotations

from datetime import date, datetime, timedelta

from django.core.cache import cache
from django.utils import timezone

BEFORE = timedelta(minutes=30)
AFTER = timedelta(minutes=5)
LATE_LIMIT = timedelta(hours=3)        # насколько поток Lynx может продлить день после расчётного конца
CACHE_SECONDS = 60


def day_window(spans: list[tuple[datetime, datetime]], last_data: datetime | None = None):
    """(начало, конец) показа кнопки по кругам видов дня [(старт, конец)] или None, если расписания нет."""
    if not spans:
        return None
    first = min(s for s, _ in spans)
    last = max(e for _, e in spans)
    if last_data is not None and last < last_data <= last + LATE_LIMIT:
        last = last_data
    return first - BEFORE, last + AFTER


def is_open(window, now: datetime) -> bool:
    """Расписания нет (None): весь день, как раньше."""
    return window is None or window[0] <= now <= window[1]


def _spans(competition, day: date) -> list[tuple[datetime, datetime]]:
    from . import timetable

    events = competition.events.select_related("discipline", "age_group").prefetch_related("heats__entries")
    return [(bar.start, bar.end) for _, bar in timetable._bars(events) if bar.start.date() == day]


def _last_data(competition, day: date) -> datetime | None:
    from django.db.models import Max

    from apps.lynx.models import LiveAttempt, LiveRun

    stamps = [LiveRun.objects.filter(competition=competition, updated_at__date=day).aggregate(m=Max("updated_at"))["m"],
              LiveAttempt.objects.filter(competition=competition, updated_at__date=day).aggregate(m=Max("updated_at"))["m"]]
    stamps = [s for s in stamps if s]
    return max(stamps) if stamps else None


def window_for(competition, day: date):
    """Окно показа на день; считается раз в минуту на соревнование (запрашивается на каждой странице сайта)."""
    key = f"online-window:{competition.pk}:{day.isoformat()}"
    try:
        hit = cache.get(key)
    except Exception:  # noqa: BLE001  Redis недоступен: считаем без кеша
        hit = None
    if hit is not None:
        return hit or None                      # пустой кортеж: расписания нет
    win = day_window(_spans(competition, day), _last_data(competition, day))
    try:
        cache.set(key, win or (), CACHE_SECONDS)
    except Exception:  # noqa: BLE001
        pass
    return win


def online_open(competition, now: datetime | None = None) -> bool:
    now = now or timezone.now()
    return is_open(window_for(competition, timezone.localdate(now)), now)


def data_since(competition, since: datetime, until: datetime | None = None) -> bool:
    """С since по until приходили данные Lynx или вводили результаты (соревнование без заявок)."""
    from apps.lynx.models import LiveAttempt, LiveRun
    from apps.protocols.models import HeatEntry

    span = {"updated_at__gt": since, "updated_at__lte": until or timezone.now()}
    return (LiveRun.objects.filter(competition=competition, **span).exists()
            or LiveAttempt.objects.filter(competition=competition, **span).exists()
            or HeatEntry.objects.filter(heat__event__competition=competition, **span).exists())
