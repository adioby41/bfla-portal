"""Техническое расписание: все виды лежат на графике по секторам и дорожке, видно, что идёт сейчас и что дальше.

Строки графика: беговые, высота и шест, длина и тройной, метания. Мужские виды синие, женские красные; серый участок
перед видом это разминка: бег 5 минут, длина, тройной и метания 20, высота 30, шест 40.

Длительность вида считается сама: бег: число забегов на интервал между забегами (не меньше 5 минут и не короче самой дистанции);
техника: по числу участников (3 минуты на спортсмена в длине, тройном и метаниях, 4 в высоте и с шестом), не короче
30 минут. Секретарь может поправить длительность любого круга вручную (CompetitionEvent.schedule_durations)."""

from __future__ import annotations

from dataclasses import dataclass, field
import math
from datetime import datetime, timedelta

from django.utils import timezone

FIELD_GROUPS = ("jump_h", "jump_v", "throw")
LANES = ["Беговые", "Высота / Шест", "Длина / Тройной", "Метания", "Многоборье"]
ROUND_SHORT = {"забеги": "заб", "полуфинал": "п/ф", "финал": "ф", "финал А": "ф.А", "финал Б": "ф.Б",
               "квалификация": "кв"}

ROW_H = 50                 # подпись над полосой и сама полоса
NAME_W = 150
CHAR_W = 6.4               # средняя ширина знака подписи, пикселей
MAX_MINUTES = 600


@dataclass
class Bar:
    title: str                 # короткая подпись: «400шт М заб»
    full: str                  # полное название для подсказки и таблицы
    start: datetime
    end: datetime
    sex: str = ""
    lead: int = 0              # минут разминки до старта
    left: int = 0              # пиксели от начала шкалы
    width: int = 0
    lead_width: int = 0
    span: int = 0              # сколько места занимает вместе с подписью (для раскладки по строкам)
    state: str = ""            # now, next, done или пусто
    row: int = 0               # строка внутри сектора, если виды идут одновременно
    event_id: int = 0
    key: str = ""              # круг вида: ключ правки длительности
    minutes: int = 0           # длительность на графике
    auto_minutes: int = 0      # расчётная длительность
    manual: bool = False       # длительность поправлена вручную
    athletes: int = 0
    heats: int = 0

    @property
    def top(self) -> int:
        return self.row * ROW_H + 4

    @property
    def css(self) -> str:
        return {"M": "m", "F": "f"}.get(self.sex, "x")


@dataclass
class Lane:
    name: str
    bars: list[Bar] = field(default_factory=list)
    rows: int = 1

    @property
    def height(self) -> int:
        return self.rows * ROW_H + 8


def lane_name(event) -> str:
    d = event.discipline
    if d.group == "jump_v":
        return LANES[1]
    if d.group == "jump_h":
        return LANES[2]
    if d.group == "throw":
        return LANES[3]
    if d.group == "combined":
        return LANES[4]
    return LANES[0]


def round_key(key) -> str:
    """Ключ круга для сохранённой длительности: «single», «1:», «3:Финал А»."""
    return f"{key[0]}:{key[1]}" if isinstance(key, tuple) else str(key)


def warmup_minutes(event) -> int:
    """Разминка на месте перед видом: бег 5 минут, длина, тройной и метания 20, высота 30, шест 40."""
    group, code = event.discipline.group, event.discipline.code
    if group == "jump_v":
        return 40 if "pole" in code else 30
    if group in FIELD_GROUPS:
        return 20
    return 5


def auto_minutes(event, athletes: int, heats: int) -> int:
    """Расчётная длительность круга, минут."""
    group = event.discipline.group
    if group in FIELD_GROUPS:
        per = 4 if group == "jump_v" else 3
        return max(30, per * max(athletes, 1))
    # забег не короче самого бега: дистанция по среднему темпу плюс 3 минуты на выход и уход с дорожки
    pace = 6.0 if group == "walk" else 4.0
    running = math.ceil((event.discipline.distance_m or 0) / 1000 * pace) + 3
    return max(event.heat_interval, 5, running) * max(heats, 1)


def duration(event, athletes: int) -> timedelta:
    """Длительность вида целиком (как раньше, для других расчётов)."""
    return timedelta(minutes=auto_minutes(event, athletes, len(list(event.heats.all()))))


def clean_minutes(value) -> int | None:
    """Минуты из формы: целое от 1 до 600, иначе None (считать автоматически)."""
    try:
        minutes = int(str(value).strip())
    except (TypeError, ValueError):
        return None
    return minutes if 1 <= minutes <= MAX_MINUTES else None


def save_durations(competition, post) -> int:
    """Сохраняет правки секретаря: поля «dur-<id вида>-<ключ круга>». Пустое поле возвращает автоматический расчёт."""
    changed = 0
    events = {e.pk: e for e in competition.events.all()}
    updates: dict[int, dict] = {}
    for name, value in post.items():
        if not name.startswith("dur-"):
            continue
        _, event_id, key = name.split("-", 2)
        if not event_id.isdecimal() or int(event_id) not in events:
            continue
        updates.setdefault(int(event_id), {})[key] = clean_minutes(value)
    for event_id, values in updates.items():
        event = events[event_id]
        stored = dict(event.schedule_durations or {})
        before = dict(stored)
        for key, minutes in values.items():
            if minutes is None:
                stored.pop(key, None)
            else:
                stored[key] = minutes
        if stored != before:
            event.schedule_durations = stored
            event.save(update_fields=["schedule_durations"])
            changed += 1
    return changed


def short_title(event, label: str) -> str:
    d = event.discipline
    parts = [d.short_name or d.name, event.sex_label]
    if event.age_group.category != "SEN":
        parts.append(event.age_group.get_category_display())
    if label:
        parts.append(ROUND_SHORT.get(label, label))
    return " ".join(p for p in parts if p)


def _bars(events) -> list[tuple[str, Bar]]:
    from . import rounds

    out = []
    for event in events:
        heats = list(event.heats.all())
        for item in rounds.rows(event):
            key = item["key"]
            if isinstance(key, tuple):
                in_round = [h for h in heats if (h.round, h.name) == key]
            else:
                in_round = heats
            athletes = sum(len(h.entries.all()) for h in in_round)
            auto = auto_minutes(event, athletes, len(in_round))
            rkey = round_key(key)
            manual = clean_minutes((event.schedule_durations or {}).get(rkey))
            minutes = manual or auto
            start = timezone.localtime(item["start"])
            full = event.short_label + (f" · {item['label']}" if item["label"] else "")
            out.append((lane_name(event), Bar(
                title=short_title(event, item["label"]), full=full, start=start, end=start + timedelta(minutes=minutes),
                sex=event.sex, lead=warmup_minutes(event), event_id=event.pk, key=rkey, minutes=minutes,
                auto_minutes=auto, manual=manual is not None, athletes=athletes, heats=len(in_round))))
    return out


def build(competition, events, now: datetime | None = None, fit_width: int | None = None) -> dict:
    """День → {"lanes", "hours", "ticks", "marker", "width", "rows"}. Шкала умещается в fit_width пикселей
    (экран 1000, PDF 830), но не мельче 2 пикселей на минуту на экране: длинный день прокручивается."""
    now = now or timezone.now()
    screen = fit_width is None
    fit = fit_width or 1000
    per_day: dict = {}
    for lane, bar in _bars(events):
        per_day.setdefault(bar.start.date(), []).append((lane, bar))
    result = {}
    for day, items in sorted(per_day.items()):
        first = min(b.start - timedelta(minutes=b.lead) for _, b in items)
        first = first.replace(minute=0, second=0, microsecond=0)
        last = max(b.end for _, b in items)
        last = (last + timedelta(minutes=59)).replace(minute=0, second=0, microsecond=0)
        minutes = max((last - first).total_seconds() / 60, 60)
        ppm = fit / minutes
        if screen:
            ppm = min(4.0, max(2.0, ppm))
        width = int(minutes * ppm)

        def x(moment) -> int:
            return int((moment - first).total_seconds() / 60 * ppm)

        lanes: dict[str, Lane] = {}
        for name, bar in sorted(items, key=lambda i: (i[1].start, i[1].title)):
            bar.left = x(bar.start)
            bar.width = max(int(bar.minutes * ppm), 6)
            bar.lead_width = min(int(bar.lead * ppm), bar.left)
            bar.span = max(bar.width, int(len(bar.title) * CHAR_W) + 6)
            bar.state = "now" if bar.start <= now < bar.end else "done" if bar.end <= now else ""
            lanes.setdefault(name, Lane(name)).bars.append(bar)
        upcoming = sorted((b for lane in lanes.values() for b in lane.bars if b.start > now), key=lambda b: b.start)
        for bar in upcoming[:3]:
            bar.state = "next"
        for lane in lanes.values():
            ends: list[int] = []                           # правый край последнего вида в каждой строке сектора
            for bar in lane.bars:
                for i, edge in enumerate(ends):
                    if edge + 6 <= bar.left:
                        bar.row, ends[i] = i, bar.left + bar.span
                        break
                else:
                    bar.row = len(ends)
                    ends.append(bar.left + bar.span)
            lane.rows = max(len(ends), 1)
        order = sorted(lanes.values(), key=lambda lane: LANES.index(lane.name))
        hours, ticks, t = [], [], first
        while t <= last:
            hours.append({"label": t.strftime("%H:%M"), "left": x(t)})
            t += timedelta(hours=1)
        t = first
        while t < last:
            if t.minute:
                ticks.append({"left": x(t), "label": f"{t.minute}", "half": t.minute == 30})
            t += timedelta(minutes=10)
        marker = None
        local_now = timezone.localtime(now)
        if first <= local_now <= last:
            marker = x(local_now)
        rows = sorted((b for lane in order for b in lane.bars), key=lambda b: (b.start, b.title))
        lane_of = {id(b): lane.name for lane in order for b in lane.bars}
        result[day] = {"lanes": order, "hours": hours, "ticks": ticks, "marker": marker, "width": width,
                       "name_w": NAME_W, "from": first, "to": last, "show_ticks": ppm >= 1.6,
                       "rows": [{"bar": b, "lane": lane_of[id(b)]} for b in rows]}
    return result
