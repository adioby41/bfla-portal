"""Техническое расписание: все виды лежат на графике по секторам и дорожке, видно, что идёт сейчас и что дальше.

Длительность вида: бег: число забегов на интервал между забегами (не меньше 5 минут на забег); техника: по числу
участников (3 минуты на спортсмена в горизонтальных прыжках и метаниях, 4 в высоте и с шестом), не короче 30 минут.
Если у вида есть забеги с временем, берутся они."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta

from django.utils import timezone

FIELD_GROUPS = ("jump_h", "jump_v", "throw")
VERTICAL = ("jump_v",)


@dataclass
class Bar:
    title: str
    start: datetime
    end: datetime
    left: int = 0              # пиксели от начала шкалы
    width: int = 0
    state: str = ""            # now, next, done или пусто
    row: int = 0               # строка внутри сектора, если виды идут одновременно

    @property
    def top(self) -> int:
        return self.row * ROW_H + 6


@dataclass
class Lane:
    name: str
    bars: list[Bar] = field(default_factory=list)
    rows: int = 1

    @property
    def height(self) -> int:
        return self.rows * ROW_H + 12


ROW_H = 46
NAME_W = 170
MIN_BAR = 84


def duration(event, athletes: int) -> timedelta:
    group = event.discipline.group
    heats = list(event.heats.all())
    if group in FIELD_GROUPS:
        per = 4 if group in VERTICAL or event.discipline.code in ("high-jump", "pole-vault") else 3
        return timedelta(minutes=max(30, per * max(athletes, 1)))
    count = max(len(heats), 1)
    return timedelta(minutes=max(event.heat_interval, 5) * count)


def lane_name(event) -> str:
    d = event.discipline
    if d.group in FIELD_GROUPS:
        return d.name
    return "Беговая дорожка"


def build(competition, events, now: datetime | None = None, fit_width: int | None = None) -> dict:
    """День → {"lanes", "hours", "marker", "width", ...}. fit_width: уместить шкалу в столько пикселей (для PDF),
    иначе 4 пикселя на минуту с прокруткой."""
    now = now or timezone.now()
    from . import rounds

    per_day: dict = {}
    for event in events:
        athletes = sum(h.entries.count() for h in event.heats.all())
        for item in rounds.rows(event):
            start = item["start"]
            end = start + duration(event, athletes)
            if event.discipline.group not in FIELD_GROUPS:
                key = item["key"]
                in_round = [h for h in event.heats.all() if (h.round, h.name) == key] if isinstance(key, tuple) else []
                end = start + timedelta(minutes=max(event.heat_interval, 5) * max(len(in_round), 1))
            start, end = timezone.localtime(start), timezone.localtime(end)
            title = event.short_label + (f" · {item['label']}" if item["label"] else "")
            per_day.setdefault(start.date(), []).append((lane_name(event), Bar(title, start, end)))
    result = {}
    for day, items in sorted(per_day.items()):
        first = min(b.start for _, b in items).replace(minute=0, second=0, microsecond=0)
        last = max(b.end for _, b in items)
        last = (last + timedelta(minutes=59)).replace(minute=0, second=0, microsecond=0)
        minutes = max((last - first).total_seconds() / 60, 60)
        ppm = min(4.0, fit_width / minutes) if fit_width else 4.0
        width = int(minutes * ppm)
        lanes: dict[str, Lane] = {}
        for name, bar in sorted(items, key=lambda x: x[1].start):
            bar.left = int((bar.start - first).total_seconds() / 60 * ppm)
            bar.width = max(int((bar.end - bar.start).total_seconds() / 60 * ppm), MIN_BAR if not fit_width else 46)
            bar.state = "now" if bar.start <= now < bar.end else "done" if bar.end <= now else ""
            lanes.setdefault(name, Lane(name)).bars.append(bar)
        upcoming = sorted((b for lane in lanes.values() for b in lane.bars if b.start > now), key=lambda b: b.start)
        for bar in upcoming[:3]:
            bar.state = "next"
        for lane in lanes.values():
            ends: list[int] = []                           # правый край последнего вида в каждой строке сектора
            for bar in lane.bars:
                for i, edge in enumerate(ends):
                    if edge + 4 <= bar.left:
                        bar.row, ends[i] = i, bar.left + bar.width
                        break
                else:
                    bar.row = len(ends)
                    ends.append(bar.left + bar.width)
            lane.rows = max(len(ends), 1)
        order = sorted(lanes.values(), key=lambda l: (l.name != "Беговая дорожка", l.name))
        hours, t = [], first
        while t <= last:
            hours.append({"label": t.strftime("%H:%M"), "left": int((t - first).total_seconds() / 60 * ppm)})
            t += timedelta(hours=1)
        marker = None
        local_now = timezone.localtime(now)
        if first <= local_now <= last:
            marker = int((local_now - first).total_seconds() / 60 * ppm)
        result[day] = {"lanes": order, "hours": hours, "marker": marker, "width": width, "name_w": NAME_W,
                       "from": first, "to": last}
    return result
