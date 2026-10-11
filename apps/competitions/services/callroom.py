"""Расписание call room: время, к которому спортсмены приходят в зону вызова. Считается от начала вида.

Бег: за competition.callroom_track_min минут до старта, техника: за callroom_field_min минут до начала.
Если у вида несколько забегов, берётся время первого (потоки техники начинаются вместе)."""

from __future__ import annotations

from datetime import timedelta

from django.utils import timezone

FIELD_GROUPS = ("jump_h", "jump_v", "throw")


def call_time(competition, event):
    """Когда спортсмены вида должны быть в call room, или None, если у вида нет времени."""
    starts = [h.start_at for h in event.heats.all() if h.start_at] if event.heats.all() else []
    start = min(starts) if starts else event.start_at
    if start is None:
        return None, None
    minutes = competition.callroom_field_min if event.discipline.group in FIELD_GROUPS else competition.callroom_track_min
    return start, start - timedelta(minutes=minutes)


def schedule(competition, events) -> dict:
    """День → строки (call room, начало, название вида) по возрастанию времени вызова."""
    days: dict = {}
    for event in events:
        start, call = call_time(competition, event)
        if start is None:
            continue
        row = {"call": timezone.localtime(call), "start": timezone.localtime(start), "title": event.short_label}
        days.setdefault(row["start"].date(), []).append(row)
    return {d: sorted(rows, key=lambda r: (r["call"], r["start"])) for d, rows in sorted(days.items())}
