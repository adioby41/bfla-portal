"""Приём данных FieldLynx в базу: попытки (неофициально), текущий спортсмен на секторе, таймер, перенос в протокол.

Принимаются данные только в соревнование с отметкой «в эфире» (Competition.lynx_live). Вид находится по номеру вида Lynx,
спортсмен по нагрудному номеру."""

from __future__ import annotations

from datetime import timedelta
from decimal import Decimal

from django.db import transaction
from django.utils import timezone

from apps.competitions.models import Competition
from apps.entries.services import open_start
from apps.protocols.models import Heat, HeatEntry
from apps.protocols.services import results_apply

from ..models import LiveAttempt, LiveRun, LiveState
from . import field_stream as fs
from . import marks as mark_flags
from . import finish_stream as finish
from . import ports as port_map
from . import push
from . import rif as rif_service

TIMER_STALE = timedelta(seconds=5)


def live_competition(group: int = 0) -> Competition | None:
    """Соревнование в эфире для группы портов: в каждой группе одно. Только в свои даты (±1 день):
    забытый «эфир» прошлого старта не должен принимать данные следующего соревнования."""
    today = timezone.localdate()
    return (Competition.objects.filter(lynx_live=True, lynx_ports=True, lynx_group=group,
                                       start_date__lte=today + timedelta(days=1), end_date__gte=today - timedelta(days=1))
            .order_by("-id").first())


def _state(comp: Competition, notebook: int) -> LiveState:
    return LiveState.objects.get_or_create(competition=comp, notebook=notebook)[0]


def apply_row(comp: Competition, notebook: int, row: fs.FieldRow) -> None:
    """Пакет результата: вызов спортсмена на сектор или записанная попытка."""
    if row.event_no is None or row.bib is None:
        return
    now = timezone.now()
    event = comp.events.filter(lynx_number=row.event_no).select_related("discipline").first()
    if row.called:
        state = _state(comp, notebook)
        state.event_no, state.bib, state.name, state.attempt, state.called_at = (
            row.event_no, row.bib, row.name, row.attempt, now)
        state.save()
        push.notify(comp.pk, {"t": "now"}, event_no=row.event_no)
        return
    if not store_attempt(comp, row, event):
        return
    state = _state(comp, notebook)
    if state.bib != row.bib or state.event_no != row.event_no:
        state.event_no, state.bib, state.name, state.attempt = row.event_no, row.bib, row.name, row.attempt
        state.save()
    push.notify(comp.pk, {"t": "tables"}, event_no=row.event_no)


def attempt_key(comp: Competition, row: fs.FieldRow, event) -> tuple[dict, dict] | None:
    """Ключ попытки в базе и её поля по пакету FieldLynx; None, если попытки в пакете нет (только вызов)."""
    vertical = bool(event and event.discipline.group == "jump_v")
    key = dict(competition=comp, event_no=row.event_no, round=row.round or 1, bib=row.bib)
    common = dict(event=event, name=row.name, team=row.team, place=row.place)
    if vertical:
        height, cell = fs.split_height(row.mark)
        if height is None or not cell:
            return None  # вызван на высоту, попыток ещё нет
        return {**key, "attempt": 0, "height": height}, {**common, "cell": cell}
    value, kind = fs.horizontal_mark(row.mark)
    if row.attempt is None or (value is None and not kind):
        return None
    return ({**key, "attempt": row.attempt, "height": 0},
            {**common, "mark": value, "kind": kind, "wind": fs.parse_wind(row.wind)})


def store_attempt(comp: Competition, row: fs.FieldRow, event) -> bool:
    """Попытка из пакета в базу. False: попытки в пакете нет или это дубль без изменений."""
    found = attempt_key(comp, row, event)
    if found is None:
        return False
    key, fields = found
    # Дубль того же пакета не трогает попытку: повторные кадры FieldLynx не должны снимать утверждение
    existing = LiveAttempt.objects.filter(**key).first()
    if existing is not None and all(getattr(existing, k) == v for k, v in fields.items()):
        return False
    LiveAttempt.objects.update_or_create(**key, defaults={**fields, "approved_at": None})
    if comp.is_open_mode and event is not None:
        # без заявок: спортсмен, которого прислал FieldLynx, сам встаёт в поток вида
        _sync_participants(event, open_start.lynx_field_round(event, row.round), 1,
                           [{"bib": row.bib, "name": row.name, "team": row.team}])
    return True


def apply_timer(comp: Competition, notebook: int, row: fs.TimerRow) -> None:
    state = _state(comp, notebook)
    state.timer_seconds, state.timer_at = row.seconds, timezone.now()
    state.save(update_fields=["timer_seconds", "timer_at"])
    push.notify(comp.pk, {"t": "timer", "n": notebook, "s": row.seconds})


def apply_run(comp: Competition, run: finish.FinishRun) -> None:
    """Забег из FinishLynx: хранится целиком и заменяется каждым кадром. Принятый секретарём забег снова
    становится непринятым, только если данные действительно изменились: Lynx повторяет один и тот же кадр
    по кругу, дубли не должны снимать утверждение."""
    if run.event_no is None:
        return
    event = comp.events.filter(lynx_number=run.event_no).select_related("discipline").first()
    rows = [{"place": r.place, "status": r.status, "lane": r.lane, "bib": r.bib, "name": r.name, "team": r.team,
             "time": r.time, "reaction": r.reaction, "note": r.note} for r in run.rows]
    fields = {"event": event, "event_name": run.event_name, "wind": run.wind_text, "lynx_official": run.lynx_official,
              "finished": run.finished, "rows": rows}
    existing = LiveRun.objects.filter(competition=comp, event_no=run.event_no, round=run.round or 1,
                                      heat=run.heat or 1).first()
    if existing is not None and all(getattr(existing, k) == v for k, v in fields.items()):
        return  # дубль кадра без изменений
    LiveRun.objects.update_or_create(
        competition=comp, event_no=run.event_no, round=run.round or 1, heat=run.heat or 1,
        defaults={**fields, "approved_at": None})
    if comp.is_open_mode and event is not None:
        # без заявок: состав забега из FinishLynx становится стартовым списком (номер, дорожка, имя, команда)
        _sync_participants(event, run.round or 1, run.heat or 1, rows)
    push.notify(comp.pk, {"t": "tables"}, event_no=run.event_no)


def _sync_participants(event, round_no: int, heat_no: int, rows: list[dict]) -> None:
    """Сбой добавления участников не должен останавливать приём результатов Lynx."""
    import logging

    try:
        open_start.sync_from_lynx(event, round_no, heat_no, rows)
    except Exception:  # noqa: BLE001
        logging.getLogger(__name__).exception("Участники из Lynx не добавлены")


def handle_frame(port: int, frame: str) -> None:
    info = port_map.port_info(port)
    if info is None:
        return
    group, role, notebook = info
    comp = live_competition(group)
    if comp is None:
        return
    handle_role(comp, role, notebook, frame)


CLOCK_WINDOW = timedelta(seconds=60)   # бегущее время забега не менялось дольше: забег не «в лайве» (Дима 21.12)


def _clock_key(comp_id: int) -> str:
    return f"lynx:clock:{comp_id}"


def note_clock(comp: Competition, text: str) -> None:
    """Бегущее время забега с табло FinishLynx (кадр T). Запоминаем, когда оно последний раз менялось:
    забег в лайве только пока время идёт (Рождественские старты: пробный забег судей висел в лайве час)."""
    from django.core.cache import cache

    text = (text or "").strip()
    if not text:
        return
    key = _clock_key(comp.pk)
    now = timezone.now()
    prev = cache.get(key) or {}
    if prev.get("text") == text:
        return
    cache.set(key, {"text": text, "changed": now.timestamp()}, 24 * 3600)
    if not clock_running(comp.pk, now - timedelta(seconds=1), prev):
        push.notify(comp.pk, {"t": "tables"})        # время пошло после паузы: забег появляется в лайве сразу


def clock_running(comp_id: int, now=None, state: dict | None = None) -> bool:
    """Бегущее время забега менялось меньше минуты назад."""
    from django.core.cache import cache

    try:
        state = cache.get(_clock_key(comp_id)) if state is None else state
    except Exception:  # noqa: BLE001 кеш недоступен: считаем, что время не идёт
        return False
    if not state:
        return False
    now = now or timezone.now()
    return now.timestamp() - state.get("changed", 0) < CLOCK_WINDOW.total_seconds()


def handle_role(comp: Competition, role: str, notebook: int, frame: str) -> None:
    """Кадр Lynx в соревнование: роль потока (finish, finish_board, field, field_board) и номер сектора.
    Одинаково для старых портов и для Сборщика LIMIT."""
    if role in ("finish", "finish_board"):
        run = finish.parse_run(frame)
        if run is not None:
            apply_run(comp, run)
            return
        kind, sep, rest = frame.partition(fs.STX)
        if kind == "T" and sep:
            note_clock(comp, rest.partition(fs.ETX)[0])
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
        self._rif: dict[tuple[int, str], rif_service.RifStream] = {}

    def _feed_reaction(self, port: int, peer: str, data: bytes) -> int:
        """Порт реакции: ReacTime шлёт RIF обычным текстом, реакции пишутся в забеги соревнования «в эфире»."""
        info = port_map.port_info(port)
        comp = live_competition(info[0]) if info else None
        if comp is None:
            return 0
        stream = self._rif.setdefault((port, peer), rif_service.RifStream())
        complete = stream.feed(data)
        if not complete:
            return 0
        report = rif_service.apply_rif(comp, f"порт {port}", complete)
        if report.applied:
            push.notify(comp.pk, {"t": "tables"})
        return report.applied

    def feed(self, port: int, peer: str, data: bytes) -> int:
        info = port_map.port_info(port)
        if info and info[1] == "reaction":
            return self._feed_reaction(port, peer, data)
        decoder = self._decoders.setdefault((port, peer), fs.StreamDecoder())
        frames = decoder.feed(data)
        for frame in frames:
            handle_frame(port, frame)
        return len(frames)

    def close(self, port: int, peer: str) -> None:
        self._decoders.pop((port, peer), None)
        self._rif.pop((port, peer), None)


# --- что показываем и что переносим в протокол -------------------------------------------------

def missing_attempts(attempts: list[int]) -> list[int]:
    """Пропущенные номера попыток: пришли 1, 2 и 4: нет 3."""
    if not attempts:
        return []
    have = set(attempts)
    return [n for n in range(1, max(have) + 1) if n not in have]


def live_round(event) -> int | None:
    """Круг, который сейчас идёт в виде с несколькими кругами; у вида с одним кругом фильтровать не нужно."""
    if event is not None and event.multi_round:
        return _last_round(event)
    return None


def _live_filter(comp, event_no: int):
    event = comp.events.filter(lynx_number=event_no).select_related("discipline").first()
    query = LiveAttempt.objects.filter(competition=comp, event_no=event_no)
    rnd = live_round(event)
    return query.filter(round=rnd) if rnd else query


def _last_round(event) -> int:
    """Технические виды идут в Lynx по последнему созданному кругу: сначала квалификация, потом финал."""
    return max(event.heats.values_list("round", flat=True), default=3)


def start_order(comp: Competition, event_no: int) -> list[tuple[int, str, str]]:
    """Очерёдность выступления из стартового протокола вида: (нагрудный номер, имя, команда)."""
    event = comp.events.filter(lynx_number=event_no, discipline__group__in=("jump_h", "jump_v", "throw")).first()
    if event is None:
        return []                 # у бега очерёдности на секторе нет, даже если номер совпал с попытками FieldLynx
    items = (HeatEntry.objects.filter(heat__event=event, heat__round=_last_round(event), entry_row__bib__isnull=False)
             .select_related("entry_row", "athlete__region").order_by("heat__number", "position"))
    return [(i.entry_row.bib, i.athlete.full_name, i.athlete.region.name) for i in items]


def absent_bibs(order: list[int], have: set[int], current: int | None) -> set[int]:
    """Кого судья не вызывает: неявка (в FieldLynx снят), ждёт высоту. FieldLynx про неявку ничего не шлёт, поэтому
    смотрим на очерёдность: у спортсмена нет ни одной попытки, а вызывали уже того, кто идёт после него. Когда пошёл
    новый круг попыток (вызван кто-то раньше уже прыгавших), пустые пропускаются все."""
    have = set(have) | ({current} if current in order else set())
    pos = {b: i for i, b in enumerate(order)}
    absent = {b for b in order if b not in have and any(pos[o] > pos[b] for o in have if o in pos)}
    if current in pos and any(pos[o] > pos[current] for o in have if o in pos and o != current):
        absent |= {b for b in order if b not in have}
    return absent


def next_bib(order: list[int], current: int | None, skip: set[int] = frozenset()) -> int | None:
    """Кто следом за current по очерёдности (по кругу), не считая выбывших."""
    if current not in order:
        return None
    n = len(order)
    start = order.index(current)
    for step in range(1, n):
        bib = order[(start + step) % n]
        if bib not in skip:
            return bib
    return None


def _out_of_competition_bibs(comp: Competition, event_no: int) -> set[int]:
    """Номера участников вида, которые выступают вне конкурса (в/к)."""
    from apps.entries.models import EntryRow

    rows = EntryRow.entered(comp).filter(event__lynx_number=event_no).select_related("region", "region2")
    return {r.bib for r in rows if r.bib and r.scoring_part() == EntryRow.Participation.OUT_OF_COMPETITION}


def event_live_rows(comp: Competition, event_no: int, current_bib: int | None = None) -> list[dict]:
    """По спортсмену: попытки, лучший результат, пропуски. Для вертикальных: клетки по высотам.
    Участники стартового протокола без попыток тоже в списке. У строки отметка state: now (сейчас) или next (следом)."""
    rows: dict[int, dict] = {}
    start = start_order(comp, event_no)
    for a in _live_filter(comp, event_no).order_by("height", "attempt"):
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
    for bib, name, team in start:
        rows.setdefault(bib, {"bib": bib, "name": name, "team": team, "attempts": {}, "cells": {},
                              "place_lynx": None, "pending": 0})
    for row in rows.values():
        marks = [a.mark for a in row["attempts"].values() if a.mark is not None]
        row["best"] = max(marks) if marks else None
        cleared = [h for h, cell in row["cells"].items() if results_apply.normalize_cell(cell).endswith("O")]
        row["best_height"] = max(cleared) if cleared else None
        row["missing"] = missing_attempts(list(row["attempts"]))
        row["attempt_list"] = [row["attempts"].get(n) for n in range(1, max(row["attempts"], default=0) + 1)]
    position = {bib: i for i, (bib, _, _) in enumerate(start)}
    # места как в протоколе: высота/шест по неудачам (TR 26.8), длина/метания по следующей лучшей попытке;
    # вне конкурса (в/к) места не получают (Дима 21.12.2026)
    vk = _out_of_competition_bibs(comp, event_no)
    ranking = {bib: row for bib, row in rows.items() if bib not in vk}
    if any(row["cells"] for row in ranking.values()):
        from apps.protocols.services.results import HeightRecord, rank_vertical
        ranked = rank_vertical([(bib, HeightRecord({h: results_apply.normalize_cell(c)
                                                    for h, c in row["cells"].items()})) for bib, row in ranking.items()])
    else:
        from apps.protocols.services.results import rank_horizontal
        ranked = rank_horizontal([(bib, [a.mark for a in row["attempts"].values() if a.mark is not None])
                                  for bib, row in ranking.items()])
    places = {r.key: r.place for r in ranked}
    rank_no = {r.key: n for n, r in enumerate(ranked)}
    for bib, row in rows.items():
        row["place"] = places.get(bib)
        row["vk"] = bib in vk
    ordered = sorted(rows.values(), key=lambda r: (
        r["place"] is None, rank_no[r["bib"]] if r["place"] is not None else 0,
        position.get(r["bib"], 10**6), r["bib"]))
    event = comp.events.filter(lynx_number=event_no).select_related("discipline", "competition", "age_group").first()
    if event is not None:
        bibs = mark_flags.bib_athletes(comp)
        bench = mark_flags.Benchmarks(event, [bibs.get(b) for b in rows])
        for row in rows.values():
            value = row["best_height"] or row["best"]
            wind = next((a.wind for a in row["attempts"].values() if a.mark == row["best"]), None)
            row["flags"] = bench.flags(bibs.get(row["bib"]), value, wind)
    else:
        for row in rows.values():
            row["flags"] = []
    # кто сейчас и кто следом
    order = [bib for bib, _, _ in start] or [r["bib"] for r in sorted(rows.values(), key=lambda r: r["bib"])]
    out = {bib for bib, r in rows.items() if r["cells"] and list(r["cells"].values())[-1].endswith("XXX")}
    out |= {bib for bib, r in rows.items() if any(a.kind == "DNS" for a in r["attempts"].values())}
    out |= absent_bibs(order, {bib for bib, r in rows.items() if r["cells"] or r["attempts"]}, current_bib)
    nxt = next_bib(order, current_bib, skip=out)
    for row in ordered:
        row["state"] = "now" if row["bib"] == current_bib else "next" if row["bib"] == nxt else ""
    return ordered


@transaction.atomic
def approve_event(event) -> dict:
    """Секретарь принимает онлайн-результаты вида: попытки идут в протокол, места считаются по правилам."""
    comp = event.competition
    group = event.discipline.group
    items = {i.entry_row.bib: i for i in HeatEntry.objects.filter(heat__event=event, heat__round=_last_round(event)).select_related("entry_row")
             if i.entry_row.bib}
    live = list(_live_filter(comp, event.lynx_number))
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
    count = _live_filter(comp, event.lynx_number).exclude(bib__in=unmatched).update(approved_at=now)
    return {"athletes": len(by_bib) - len(unmatched), "attempts": count, "unmatched": sorted(unmatched)}


def run_display(run: LiveRun, bibs: dict[int, int] | None = None) -> dict:
    """Строки забега для страницы: время как пришло, реакция, фальстарт (меньше 0,100 с), отметки NR, PB, SB."""
    bench = None
    if run.event is not None and run.event.discipline.group in ("run", "hurdles", "steeple", "walk"):
        bibs = bibs if bibs is not None else mark_flags.bib_athletes(run.competition)
        bench = mark_flags.Benchmarks(run.event, [bibs.get(r["bib"]) for r in run.rows])
    rows = []
    for r in run.rows:
        reaction = r.get("reaction") or ""
        value = rif_service._decimal(reaction) if reaction else None
        flags = []
        if bench is not None and not r["status"] and r["time"]:
            seconds = finish.FinishRow(None, "", None, None, "", "", r["time"], "").seconds
            if seconds is not None:
                from apps.protocols.services.results import round_time_up

                flags = bench.flags((bibs or {}).get(r["bib"]), round_time_up(seconds))
        rows.append({**r, "reaction_value": value, "false_start": rif_service.is_false_start(value), "flags": flags})
    top3 = [r for r in rows if r["place"] and r["place"] <= 3 and not r["status"]]
    top3.sort(key=lambda r: r["place"])
    return {"run": run, "rows": rows, "top3": top3}


@transaction.atomic
def approve_run(run: LiveRun) -> dict:
    """Секретарь принимает забег FinishLynx в протокол: время (округление вверх до 0,01), статус, реакция, ветер."""
    from apps.protocols.services.results import round_time_up, split_by_thousandths

    heat = Heat.objects.filter(event__competition=run.competition, event__lynx_number=run.event_no, round=run.round,
                               number=run.heat).select_related("event__discipline").first()
    if heat is None:
        from apps.protocols.services import combined_parts

        found = combined_parts.locate(run.competition, run.event_no)
        if found is None:
            return {"applied": 0, "unmatched": [r["bib"] for r in run.rows], "no_heat": True}
        event, index = found                                 # вид многоборья (9401, 9402, …)
        rows = [{"bib": r["bib"], "status": r["status"],
                 "time": finish.FinishRow(None, "", None, None, "", "", r["time"], "").seconds if r.get("time") else None,
                 "reaction": rif_service._decimal(r["reaction"]) if r.get("reaction") else None} for r in run.rows]
        wind = None if run.competition.is_indoor else finish.FinishRun(False, "", run.wind, None, None, None).wind
        res = combined_parts.apply_track_rows(event, index, rows, wind, "lynx", heat=run.heat)
        if res["applied"]:
            run.approved_at = timezone.now()
            run.save(update_fields=["approved_at"])
        return {**res, "no_heat": False}
    from apps.protocols.services.start_lists import joint_heats

    together = joint_heats(heat)                # общий старт нескольких видов: один забег в Lynx
    entries = {e.entry_row.bib: e for e in HeatEntry.objects.filter(heat__in=together).select_related("entry_row")
               if e.entry_row.bib}
    wind = None if run.competition.is_indoor else finish.FinishRun(
        False, "", run.wind, None, None, None).wind
    applied, unmatched = 0, []
    raw = {r["bib"]: finish.FinishRow(None, "", None, None, "", "", r["time"], "").seconds
           for r in run.rows if not r["status"] and r["time"]}
    split = split_by_thousandths(raw)        # равны в сотых, разные в тысячные: храним тысячные и показываем их
    for r in run.rows:
        entry = entries.get(r["bib"])
        if entry is None:
            unmatched.append(r["bib"])
            continue
        seconds = finish.FinishRow(None, "", None, None, "", "", r["time"], "").seconds
        entry.thousandths = False
        if r["status"]:
            entry.status, entry.result_value = r["status"], None
            if r.get("note") and not entry.status_note:
                entry.status_note = r["note"]
        elif seconds is not None and r["bib"] in split:
            entry.status, entry.result_value, entry.thousandths = "", seconds, True
        elif seconds is not None:
            entry.status, entry.result_value = "", round_time_up(seconds)
        else:
            continue                      # времени ещё нет: забег не закончен
        reaction = rif_service._decimal(r["reaction"]) if r.get("reaction") else None
        if reaction is not None:
            entry.reaction = reaction
        entry.wind = wind
        entry.save(update_fields=["status", "status_note", "result_value", "reaction", "wind", "thousandths"])
        applied += 1
    if applied:
        for h in together:
            results_apply.recompute_event(h.event)
        run.approved_at = timezone.now()
        run.save(update_fields=["approved_at"])
    return {"applied": applied, "unmatched": unmatched, "no_heat": False}


class StreamFeeder:
    """Приём от Сборщика LIMIT: свой разборщик на каждый поток «канал + сектор» одного ноутбука.
    Куски — части потока TCP, кадр может прийти разрезанным, поэтому буфер живёт, пока ноутбук на связи."""

    def __init__(self, competition: Competition, label: str = "") -> None:
        self.competition = competition
        self.label = label or "Сборщик LIMIT"
        self._decoders: dict[tuple[str, int], fs.StreamDecoder] = {}
        self.last_frames: list[str] = []          # что было в последнем куске: для журнала прихода

    def reset(self, ch: str, nb: int) -> None:
        self._decoders.pop((ch, nb), None)

    def prime(self, ch: str, nb: int, tail: bytes) -> None:
        """Тот же ноутбук переподключился: восстановить недособранный кадр из уже принятого хвоста потока.
        Кадры из хвоста уже разобраны раньше, второй раз они не применяются."""
        self.reset(ch, nb)
        if ch == "reaction":            # реакция без буфера: каждое сообщение — законченный блок RIF
            return
        self._decoders.setdefault((ch, nb), fs.StreamDecoder()).feed(tail)

    def feed(self, ch: str, nb: int, data: bytes) -> int:
        """Кусок байтов канала. Возвращает, сколько кадров (или реакций) разобрано."""
        if ch == "reaction":
            # Сборщик сам опрашивает ReacTime и шлёт блок RIF целиком (строка забега + строки спортсменов),
            # когда реакция изменилась (ТЗ LIMIT 15.12.2026): сразу в забег и на табло, ничего не копим.
            if not rif_service.parse_rif(data):
                return 0
            report = rif_service.apply_rif(self.competition, self.label, data)
            if report.applied:
                push.notify(self.competition.pk, {"t": "tables"})
            return report.applied
        decoder = self._decoders.setdefault((ch, nb), fs.StreamDecoder())
        frames = decoder.feed(data)
        self.last_frames = [describe_frame(ch, f) for f in frames]
        for frame in frames:
            handle_role(self.competition, ch, nb, frame)
        return len(frames)


def describe_frame(ch: str, frame: str) -> str:
    """Кадр одной строкой для журнала прихода: «забег 15/1/2: 3 из 4 с временем», «вид 10/3 № 79 попытка 3: X»."""
    if ch in ("finish", "finish_board"):
        run = finish.parse_run(frame)
        if run is not None and run.event_no is not None:
            timed = sum(1 for r in run.rows if r.time)
            return f"забег {run.event_no}/{run.round or 1}/{run.heat or 1}: {timed} из {len(run.rows)} с временем"
    row = fs.parse_frame(frame)
    if isinstance(row, fs.FieldRow) and row.event_no is not None:
        what = "вызов" if row.called else (row.mark or "")
        return f"вид {row.event_no}/{row.round or 1} № {row.bib} попытка {row.attempt}: {what}"
    if isinstance(row, fs.TimerRow):
        return f"таймер {row.text}"
    return frame.partition(fs.STX)[0][:1] or "?"
