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
    left: float = 0.0
    width: float = 0.0
    state: str = ""            # now, next, done или пусто
    row: int = 0               # строка внутри сектора, если виды идут одновременно

    @property
    def top(self) -> int:
        return self.row * 34


@dataclass
class Lane:
    name: str
    bars: list[Bar] = field(default_factory=list)
    rows: int = 1

    @property
    def height(self) -> int:
        return self.rows * 34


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


def build(competition, events, now: datetime | None = None) -> dict:
    """День → {"hours": [...], "lanes": [Lane], "from": datetime, "to": datetime}."""
    now = now or timezone.now()
    per_day: dict = {}
    for event in events:
        starts = [h.start_at for h in event.heats.all() if h.start_at]
        start = min(starts) if starts else event.start_at
        if start is None:
            continue
        athletes = sum(h.entries.count() for h in event.heats.all())
        end = start + duration(event, athletes)
        if starts and event.discipline.group not in FIELD_GROUPS:
            end = max(end, max(starts) + timedelta(minutes=max(event.heat_interval, 5)))
        start, end = timezone.localtime(start), timezone.localtime(end)
        per_day.setdefault(start.date(), []).append((lane_name(event), Bar(event.short_label, start, end)))
    result = {}
    for day, items in sorted(per_day.items()):
        first = min(b.start for _, b in items).replace(minute=0, second=0, microsecond=0)
        last = max(b.end for _, b in items)
        last = (last + timedelta(minutes=59)).replace(minute=0, second=0, microsecond=0)
        span = (last - first).total_seconds() or 3600
        lanes: dict[str, Lane] = {}
        for name, bar in sorted(items, key=lambda x: x[1].start):
            bar.left = round((bar.start - first).total_seconds() / span * 100, 2)
            bar.width = max(round((bar.end - bar.start).total_seconds() / span * 100, 2), 1.5)
            bar.state = "now" if bar.start <= now < bar.end else "done" if bar.end <= now else ""
            lanes.setdefault(name, Lane(name)).bars.append(bar)
        for lane in lanes.values():
            ends: list[datetime] = []                      # конец последнего вида в каждой строке сектора
            for bar in lane.bars:
                for i, end in enumerate(ends):
                    if end <= bar.start:
                        bar.row, ends[i] = i, bar.end
                        break
                else:
                    bar.row = len(ends)
                    ends.append(bar.end)
            lane.rows = max(len(ends), 1)
        upcoming = sorted((b for lane in lanes.values() for b in lane.bars if b.start > now), key=lambda b: b.start)
        for bar in upcoming[:3]:
            bar.state = "next"
        order = sorted(lanes.values(), key=lambda l: (l.name != "Беговая дорожка", l.name))
        hours, t = [], first
        while t <= last:
            hours.append({"label": t.strftime("%H:%M"), "left": round((t - first).total_seconds() / span * 100, 2)})
            t += timedelta(hours=1)
        marker = None
        if first <= timezone.localtime(now) <= last:
            marker = round((timezone.localtime(now) - first).total_seconds() / span * 100, 2)
        result[day] = {"lanes": order, "hours": hours, "marker": marker, "from": first, "to": last}
    return result
