"""Приём данных FieldLynx в базу: попытки (неофициально), текущий спортсмен на секторе, таймер, перенос в протокол.

Принимаются данные только в соревнование с отметкой «в эфире» (Competition.lynx_live). Вид находится по номеру вида Lynx,
спортсмен по нагрудному номеру."""

from __future__ import annotations

from datetime import timedelta
from decimal import Decimal

from django.db import transaction
from django.utils import timezone

from apps.competitions.models import Competition
from apps.protocols.models import HeatEntry
from apps.protocols.services import results_apply

from ..models import LiveAttempt, LiveState
from . import field_stream as fs
from . import ports as port_map

TIMER_STALE = timedelta(seconds=5)


def live_competition(group: int = 0) -> Competition | None:
    """Соревнование в эфире для группы портов: в каждой группе одно."""
    return Competition.objects.filter(lynx_live=True, lynx_group=group).order_by("-id").first()


def _state(comp: Competition, notebook: int) -> LiveState:
    return LiveState.objects.get_or_create(competition=comp, notebook=notebook)[0]


def apply_row(comp: Competition, notebook: int, row: fs.FieldRow) -> None:
    """Пакет результата: вызов спортсмена на сектор или записанная попытка."""
    if row.event_no is None or row.bib is None:
        return
    now = timezone.now()
    event = comp.events.filter(lynx_number=row.event_no).select_related("discipline").first()
    vertical = bool(event and event.discipline.group == "jump_v")
    if row.called:
        state = _state(comp, notebook)
        state.event_no, state.bib, state.name, state.attempt, state.called_at = (
            row.event_no, row.bib, row.name, row.attempt, now)
        state.save()
        return
    key = dict(competition=comp, event_no=row.event_no, bib=row.bib)
    common = dict(event=event, name=row.name, team=row.team, place=row.place)
    if vertical:
        height, cell = fs.split_height(row.mark)
        if height is None or not cell:
            return  # вызван на высоту, попыток ещё нет
        LiveAttempt.objects.update_or_create(**key, attempt=0, height=height,
                                             defaults={**common, "cell": cell, "approved_at": None})
    else:
        value, kind = fs.horizontal_mark(row.mark)
        if row.attempt is None or (value is None and not kind):
            return
        wind = fs.parse_wind(row.wind)
        LiveAttempt.objects.update_or_create(**key, attempt=row.attempt, height=0, defaults={
            **common, "mark": value, "kind": kind, "wind": wind, "approved_at": None})
    state = _state(comp, notebook)
    if state.bib != row.bib or state.event_no != row.event_no:
        state.event_no, state.bib, state.name, state.attempt = row.event_no, row.bib, row.name, row.attempt
        state.save()


def apply_timer(comp: Competition, notebook: int, row: fs.TimerRow) -> None:
    state = _state(comp, notebook)
    state.timer_seconds, state.timer_at = row.seconds, timezone.now()
    state.save(update_fields=["timer_seconds", "timer_at"])


def handle_frame(port: int, frame: str) -> None:
    info = port_map.port_info(port)
    if info is None:
        return
    group, role, notebook = info
    comp = live_competition(group)
    if comp is None:
        return
    row = fs.parse_frame(frame)
    if isinstance(row, fs.FieldRow) and role == "field":
        apply_row(comp, notebook, row)
    elif isinstance(row, fs.TimerRow) and role == "field_board":
        apply_timer(comp, notebook, row)


class Router:
    """По декодеру на соединение: потоки разных ноутбуков не смешиваются."""

    def __init__(self) -> None:
        self._decoders: dict[tuple[int, str], fs.StreamDecoder] = {}

    def feed(self, port: int, peer: str, data: bytes) -> int:
        decoder = self._decoders.setdefault((port, peer), fs.StreamDecoder())
        frames = decoder.feed(data)
        for frame in frames:
            handle_frame(port, frame)
        return len(frames)

    def close(self, port: int, peer: str) -> None:
        self._decoders.pop((port, peer), None)


# --- что показываем и что переносим в протокол -------------------------------------------------

def missing_attempts(attempts: list[int]) -> list[int]:
    """Пропущенные номера попыток: пришли 1, 2 и 4: нет 3."""
    if not attempts:
        return []
    have = set(attempts)
    return [n for n in range(1, max(have) + 1) if n not in have]


def event_live_rows(comp: Competition, event_no: int) -> list[dict]:
    """По спортсмену: попытки, лучший результат, пропуски. Для вертикальных: клетки по высотам."""
    rows: dict[int, dict] = {}
    for a in LiveAttempt.objects.filter(competition=comp, event_no=event_no).order_by("height", "attempt"):
        row = rows.setdefault(a.bib, {"bib": a.bib, "name": a.name, "team": a.team, "attempts": {}, "cells": {},
                                      "place_lynx": None, "pending": 0})
        row["name"], row["team"] = a.name or row["name"], a.team or row["team"]
        row["place_lynx"] = a.place or row["place_lynx"]
        if a.height:
            row["cells"][a.height] = a.cell
        else:
            row["attempts"][a.attempt] = a
        if a.approved_at is None:
            row["pending"] += 1
    for row in rows.values():
        marks = [a.mark for a in row["attempts"].values() if a.mark is not None]
        row["best"] = max(marks) if marks else None
        cleared = [h for h, cell in row["cells"].items() if cell.endswith("O")]
        row["best_height"] = max(cleared) if cleared else None
        row["missing"] = missing_attempts(list(row["attempts"]))
        row["attempt_list"] = [row["attempts"].get(n) for n in range(1, max(row["attempts"], default=0) + 1)]
    ordered = sorted(rows.values(), key=lambda r: (
        r["best_height"] is None and r["best"] is None,
        -(r["best_height"] or r["best"] or Decimal(0)), r["bib"]))
    place, last = 0, None
    for i, row in enumerate(ordered, 1):
        value = row["best_height"] or row["best"]
        if value is not None:
            if value != last:
                place = i
            last = value
            row["place"] = place
        else:
            row["place"] = None
    return ordered


@transaction.atomic
def approve_event(event) -> dict:
    """Секретарь принимает онлайн-результаты вида: попытки идут в протокол, места считаются по правилам."""
    comp = event.competition
    group = event.discipline.group
    items = {i.entry_row.bib: i for i in HeatEntry.objects.filter(heat__event=event).select_related("entry_row")
             if i.entry_row.bib}
    live = list(LiveAttempt.objects.filter(competition=comp, event_no=event.lynx_number))
    unmatched: set[int] = set()
    by_bib: dict[int, list[LiveAttempt]] = {}
    for a in live:
        by_bib.setdefault(a.bib, []).append(a)
    for bib, attempts in by_bib.items():
        item = items.get(bib)
        if item is None:
            unmatched.add(bib)
            continue
        if group == "jump_v":
            item.attempts = {f"{a.height:.2f}": a.cell for a in sorted(attempts, key=lambda a: a.height) if a.cell}
        else:
            cells = [{"m": "", "w": ""} for _ in range(6)]
            for a in attempts:
                if 1 <= a.attempt <= 6:
                    cells[a.attempt - 1] = {"m": f"{a.mark:.2f}" if a.mark is not None else (a.kind or ""),
                                            "w": "" if a.wind is None else f"{a.wind:+.1f}"}
            item.attempts = cells
        item.save(update_fields=["attempts"])
    results_apply.recompute_event(event)
    now = timezone.now()
    count = LiveAttempt.objects.filter(competition=comp, event_no=event.lynx_number).exclude(bib__in=unmatched) \
        .update(approved_at=now)
    return {"athletes": len(by_bib) - len(unmatched), "attempts": count, "unmatched": sorted(unmatched)}
