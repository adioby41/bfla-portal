"""Многоборье по видам: результат каждого вида, очки по таблицам WA, сумма и место после каждого вида.

Вид-сумма (дисциплина группы «combined») — обычный вид портала со своими забегами и записями. Его запись
(HeatEntry) хранит сумму и итоговое место, а результаты видов программы лежат в CombinedPart. Если видов нет
(внесена только сумма, как раньше), сумма остаётся введённой вручную.

Источники результатов вида: ввод секретарём, файл .lif и принятые забеги FinishLynx, попытки FieldLynx. Виды
многоборья идут в Lynx подряд с номера «combined_lynx_from» (как у eTiming: 9401 — 100 м, 9402 — длина, …).
"""

from __future__ import annotations

from decimal import Decimal, InvalidOperation

from django.db import transaction

from apps.lynx.services.lif import parse_time
from apps.scoring.services import combined as tables

from ..models import CombinedPart, HeatEntry
from . import results as rules

DISTANCE = {"60": 60, "100": 100, "200": 200, "400": 400, "800": 800, "1000": 1000, "1500": 1500,
            "60H": 60, "100H": 100, "110H": 110}
GROUP = {"HJ": "jump_v", "PV": "jump_v", "LJ": "jump_h", "SP": "throw", "DT": "throw", "JT": "throw"}
SHORT = {"60": "60", "100": "100", "200": "200", "400": "400", "800": "800", "1000": "1000", "1500": "1500",
         "60H": "60 с/б", "100H": "100 с/б", "110H": "110 с/б", "HJ": "Высота", "PV": "Шест", "LJ": "Длина",
         "SP": "Ядро", "DT": "Диск", "JT": "Копьё"}
STATUSES = {"DNS", "DNF", "DQ", "NM"}


def group(code: str) -> str:
    if code in GROUP:
        return GROUP[code]
    return "hurdles" if code.endswith("H") else "run"


def is_track(code: str) -> bool:
    return group(code) in ("run", "hurdles")


def has_wind(code: str, indoor: bool) -> bool:
    """Ветер меряется в беге до 200 м и барьерах (кроме 60 м в манеже) и в длине; в зале не меряется."""
    return not indoor and (code == "LJ" or (is_track(code) and rules.wind_affects(group(code), DISTANCE[code])))


def program(event) -> list[str]:
    """Виды по порядку: из настроек вида или стандартная программа дисциплины."""
    if (event.combined_program or "").strip():
        try:
            return tables.parse_program(event.combined_program)
        except ValueError:
            return []
    return tables.default_program(event.discipline.code, event.sex, event.competition.is_indoor)


def part_names(codes: list[str]) -> list[str]:
    return [SHORT.get(c, c) for c in codes]


# ─── разбор ввода ─────────────────────────────────────────────────────────────────────────────────────

def parse_mark(text: str) -> Decimal | None:
    text = (text or "").strip().replace(",", ".")
    try:
        value = Decimal(text)
    except InvalidOperation:
        return None
    return value if value > 0 else None


def parse_wind(text: str) -> Decimal | None:
    text = (text or "").strip().replace(",", ".").replace("−", "-")
    if not text:
        return None
    try:
        return Decimal(text).quantize(Decimal("0.1"))
    except InvalidOperation:
        return None


def parse_input(code: str, text: str) -> tuple[str, Decimal | None]:
    """«11.02», «2:45.3», «7.12», «DNS» -> (статус, значение). Пустое — ("", None). Непонятное — ValueError."""
    raw = (text or "").strip()
    if not raw:
        return "", None
    if raw.upper() in STATUSES:
        return raw.upper(), None
    value = parse_time(raw) if is_track(code) else parse_mark(raw)
    if value is None:
        raise ValueError(raw)
    return "", Decimal(str(value))


def display(part: CombinedPart) -> str:
    """Как в протоколе: время вверх до сотых (ручное — до десятых), прыжки и метания до сантиметров."""
    if part.status:
        return part.status
    if part.result_value is None:
        return ""
    if is_track(part.code):
        step = rules.time_step(group(part.code), DISTANCE[part.code], part.manual)
        return rules.format_time(part.result_value, step)
    return f"{part.result_value:.2f}"


def part_points(sex: str, part: CombinedPart) -> int | None:
    """Очки вида: результат по таблицам WA; DNF, DQ, NM — 0 (вид сделан); DNS и пусто — None (вида нет)."""
    if part.status == "DNS":
        return None
    if part.status:
        return 0
    if part.result_value is None:
        return None
    value = part.result_value
    if is_track(part.code):
        value = rules.round_time_up(value, rules.time_step(group(part.code), DISTANCE[part.code], part.manual))
    try:
        return tables.points(sex, part.code, float(value), manual=part.manual)
    except ValueError:                                  # нет таблицы для вида (нестандартная программа)
        return 0


# ─── пересчёт ─────────────────────────────────────────────────────────────────────────────────────────

def items_of(event) -> list[HeatEntry]:
    return list(HeatEntry.objects.filter(heat__event=event).select_related("entry_row", "athlete"))


def apply(event, items: list[HeatEntry]) -> bool:
    """Очки, суммы и места после каждого вида; в записи многоборья — сумма и статус. Места итоговые ставит
    results_apply (по сумме). Возвращает False, если видов ни у кого нет (сумма внесена вручную)."""
    codes = program(event)
    parts = {}
    for p in CombinedPart.objects.filter(heat_entry__in=items):
        parts.setdefault(p.heat_entry_id, {})[p.index] = p
    if not parts:
        return False
    n = max(len(codes), max(i for by in parts.values() for i in by))
    rows, part_pts = {}, {i: {} for i in range(1, n + 1)}
    for item in items:
        by = parts.get(item.pk, {})
        pts = []
        for i in range(1, n + 1):
            p = by.get(i)
            value = part_points(event.sex, p) if p else None
            pts.append(value)
            if p and not p.status and value is not None:
                part_pts[i][item.pk] = value
        rows[item.pk] = pts
    standing = tables.standings(rows, n)
    part_places = {i: tables.places(v) for i, v in part_pts.items()}
    changed = []
    for item in items:
        s = standing[item.pk]
        by = parts.get(item.pk, {})
        for i, p in by.items():
            new = (s.points[i - 1], s.totals[i - 1], s.places[i - 1], part_places[i].get(item.pk), display(p))
            if (p.points, p.total, p.place, p.part_place, p.result) != new:
                p.points, p.total, p.place, p.part_place, p.result = new
                changed.append(p)
        if not by:
            continue
        done = [p for p in by.values() if p.status or p.result_value is not None]
        absent = [p for p in done if p.status == "DNS"]
        if item.status != "DQ":
            # не вышел на вид — снялся с многоборья (TR 39.10): в итоговую классификацию не входит
            item.status = ("DNS" if len(absent) == len(done) else "DNF") if absent else ""
        totals = [t for t in s.totals if t is not None]
        item.result_value = Decimal(totals[-1]) if totals and not item.status else None
    CombinedPart.objects.bulk_update(changed, ["points", "total", "place", "part_place", "result"])
    return True


def rank(items: list[HeatEntry]) -> dict:
    """Итоговые места многоборья: по сумме очков, равная сумма делит место."""
    return tables.places({i.pk: (i.result_value if not i.status else None) for i in items})


# ─── запись результатов вида ──────────────────────────────────────────────────────────────────────────

@transaction.atomic
def save_part(event, index: int, rows: dict, source: str = "") -> int:
    """rows: id записи многоборья -> {"status", "value", "wind", "manual", "reaction", "note"} (нужные ключи).
    Пустая строка без статуса и результата удаляет вид у спортсмена. Пересчитывает вид-сумму."""
    from . import results_apply

    codes = program(event)
    if not 1 <= index <= len(codes):
        raise ValueError("нет такого вида в программе")
    code = codes[index - 1]
    items = {i.pk: i for i in HeatEntry.objects.filter(heat__event=event)}
    existing = {p.heat_entry_id: p for p in CombinedPart.objects.filter(heat_entry__in=items.values(), index=index)}
    count = 0
    for pk, data in rows.items():
        if pk not in items:
            continue
        part = existing.get(pk) or CombinedPart(heat_entry_id=pk, index=index, code=code)
        part.code = code
        for key in ("status", "result_value", "wind", "manual", "reaction", "status_note", "attempts", "heat"):
            if key in data:
                setattr(part, key, data[key])
        part.source = source
        if not part.status and part.result_value is None:
            if part.pk:
                part.delete()
            continue
        if part.status:
            part.result_value = None
        part.result = display(part)
        part.save()
        count += 1
    results_apply.recompute_event(event)
    return count


# ─── Lynx ─────────────────────────────────────────────────────────────────────────────────────────────

def locate(competition, event_no: int):
    """Номер вида Lynx -> (вид-сумма, номер вида в программе) или None."""
    if not event_no:
        return None
    for event in competition.events.filter(discipline__group="combined", combined_lynx_from__isnull=False,
                                           combined_lynx_from__lte=event_no).select_related("discipline", "competition"):
        index = event_no - event.combined_lynx_from + 1
        if 1 <= index <= len(program(event)):
            return event, index
    return None


def bib_items(event) -> dict:
    return {i.entry_row.bib: i for i in items_of(event) if i.entry_row.bib}


def apply_track_rows(event, index: int, rows: list[dict], wind: Decimal | None, source: str,
                     heat: int | None = None) -> dict:
    """Строки забега Lynx (bib, status, time в секундах, reaction) -> результаты вида многоборья.
    heat — номер забега: в протоколе вид многоборья идёт по забегам, ветер над забегом (Вера, 11.12.2026)."""
    by_bib = bib_items(event)
    data, unmatched = {}, []
    indoor = event.competition.is_indoor
    for r in rows:
        item = by_bib.get(r.get("bib"))
        if item is None:
            unmatched.append(r.get("bib"))
            continue
        status = r.get("status") or ""
        if status and status not in STATUSES:
            status = "DQ"
        seconds = r.get("time")
        if not status and seconds is None:
            continue                                 # забег не закончен
        data[item.pk] = {"status": status, "result_value": None if status else rules.round_time_up(Decimal(str(seconds))),
                         "reaction": r.get("reaction"), "wind": None if indoor else wind, "manual": False,
                         "heat": heat}
    applied = save_part(event, index, data, source) if data else 0
    return {"applied": applied, "unmatched": unmatched}


def import_field(event, index: int) -> dict:
    """Попытки FieldLynx вида многоборья -> лучший результат (длина: с ветром лучшей попытки; высота, шест:
    наибольшая взятая высота, ничего не взял — NM)."""
    from apps.lynx.models import LiveAttempt

    code = program(event)[index - 1]
    number = event.combined_lynx_from + index - 1
    by_bib = bib_items(event)
    attempts: dict[int, list] = {}
    for a in LiveAttempt.objects.filter(competition=event.competition, event_no=number):
        attempts.setdefault(a.bib, []).append(a)
    data, unmatched = {}, []
    for bib, rows in attempts.items():
        item = by_bib.get(bib)
        if item is None:
            unmatched.append(bib)
            continue
        if group(code) == "jump_v":
            cleared = [a.height for a in rows if "O" in (a.cell or "").upper() or "О" in (a.cell or "")]
            best, wind = (max(cleared) if cleared else None), None
            tried = any((a.cell or "").strip("-–") for a in rows)
            series = {f"{a.height:.2f}": (a.cell or "").upper().replace("О", "O").replace("Х", "X")
                      for a in sorted(rows, key=lambda a: a.height) if a.cell}
        else:
            marks = [a for a in rows if a.mark is not None]
            top = max(marks, key=lambda a: a.mark) if marks else None
            best, wind = (top.mark, top.wind) if top else (None, None)
            tried = any(a.kind == "X" or a.mark is not None for a in rows)
            series = [{"m": f"{a.mark:.2f}" if a.mark is not None else (a.kind or "X"),
                       "w": f"{a.wind:+.1f}" if a.wind is not None and a.mark is not None else ""}
                      for a in sorted(rows, key=lambda a: a.attempt)]
        if best is None and not tried:
            continue
        data[item.pk] = {"status": "" if best is not None else "NM", "result_value": best, "attempts": series,
                         "wind": wind if has_wind(code, event.competition.is_indoor) else None}
    applied = save_part(event, index, data, "lynx") if data else 0
    return {"applied": applied, "unmatched": unmatched}


def import_lynx(event, index: int) -> dict:
    """Кнопка «Взять из Lynx» на странице вида многоборья: забеги FinishLynx или попытки FieldLynx."""
    from apps.lynx.models import LiveRun
    from apps.lynx.services import finish_stream as finish

    if not event.combined_lynx_from:
        return {"applied": 0, "unmatched": [], "error": "не задан номер 1-го вида многоборья в Lynx"}
    code = program(event)[index - 1]
    if not is_track(code):
        return import_field(event, index)
    number = event.combined_lynx_from + index - 1
    total = {"applied": 0, "unmatched": []}
    for run in LiveRun.objects.filter(competition=event.competition, event_no=number).order_by("heat"):
        rows = []
        for r in run.rows:
            seconds = finish.FinishRow(None, "", None, None, "", "", r.get("time") or "", "").seconds if r.get("time") else None
            reaction = parse_mark(r.get("reaction") or "")
            rows.append({"bib": r.get("bib"), "status": r.get("status") or "", "time": seconds, "reaction": reaction})
        wind = finish.FinishRun(False, "", run.wind, None, None, None).wind
        res = apply_track_rows(event, index, rows, wind, "lynx", heat=run.heat)
        total["applied"] += res["applied"]
        total["unmatched"] += res["unmatched"]
    return total


def part_start(event, index: int):
    """Начало вида многоборья из настройки секретаря: datetime или None."""
    from datetime import datetime

    from django.utils import timezone

    times = event.combined_times or []
    raw = times[index - 1] if 0 < index <= len(times) else ""
    if not raw:
        return None
    for fmt in ("%Y-%m-%d %H:%M", "%Y-%m-%dT%H:%M"):
        try:
            return timezone.make_aware(datetime.strptime(raw, fmt))
        except ValueError:
            continue
    return None


def parse_times(texts: list[str], day) -> list[str]:
    """Ввод «10:00» или «05.12 10:00» по видам -> «2026-12-05 10:00»; день по умолчанию — день вида-суммы."""
    import re

    out = []
    for t in texts:
        t = (t or "").strip()
        m = re.fullmatch(r"(?:(\d{1,2})\.(\d{1,2})(?:\.(\d{4}))?\s+)?(\d{1,2})[:.](\d{2})", t)
        if not m or day is None and not m.group(1):
            out.append("")
            continue
        d, mo, y, h, mi = m.groups()
        year = int(y) if y else day.year
        date = (f"{year:04d}-{int(mo):02d}-{int(d):02d}" if d else day.isoformat())
        out.append(f"{date} {int(h):02d}:{mi}")
    return out


# ─── для протокола ────────────────────────────────────────────────────────────────────────────────────

def parts_by_item(items) -> dict:
    """id записи -> {номер вида: CombinedPart}."""
    out: dict = {}
    for p in CombinedPart.objects.filter(heat_entry__in=list(items)):
        out.setdefault(p.heat_entry_id, {})[p.index] = p
    return out


# ─── онлайн: промежуточный протокол ───────────────────────────────────────────────────────────────────

def _live_marks(event, codes: list[str], by_bib: dict) -> dict:
    """Неутверждённые данные Lynx по видам многоборья: (id записи, номер вида) -> CombinedPart (не сохраняется).
    Бег — время из забега FinishLynx, техника — лучшая попытка на сейчас (высота — наибольшая взятая)."""
    from apps.lynx.models import LiveAttempt, LiveRun
    from apps.lynx.services import finish_stream as finish

    out = {}
    if not event.combined_lynx_from:
        return out
    first, indoor = event.combined_lynx_from, event.competition.is_indoor
    numbers = range(first, first + len(codes))
    for run in LiveRun.objects.filter(competition=event.competition, event_no__in=numbers):
        index = run.event_no - first + 1
        code = codes[index - 1]
        wind = None if indoor else finish.FinishRun(False, "", run.wind, None, None, None).wind
        for r in run.rows:
            item = by_bib.get(r.get("bib"))
            if item is None:
                continue
            status = r.get("status") or ""
            seconds = finish.FinishRow(None, "", None, None, "", "", r.get("time") or "", "").seconds \
                if r.get("time") else None
            if not status and seconds is None:
                continue
            out[(item.pk, index)] = CombinedPart(
                index=index, code=code, status=status if status in STATUSES or not status else "DQ",
                result_value=None if status else rules.round_time_up(Decimal(str(seconds))),
                wind=wind if has_wind(code, indoor) else None)
    attempts: dict = {}
    for a in LiveAttempt.objects.filter(competition=event.competition, event_no__in=numbers):
        attempts.setdefault((a.bib, a.event_no - first + 1), []).append(a)
    for (bib, index), rows in attempts.items():
        item = by_bib.get(bib)
        if item is None:
            continue
        code = codes[index - 1]
        if group(code) == "jump_v":
            cleared = [a.height for a in rows if "O" in (a.cell or "").upper() or "О" in (a.cell or "")]
            best, wind = (max(cleared) if cleared else None), None
        else:
            marks = [a for a in rows if a.mark is not None]
            top = max(marks, key=lambda a: a.mark) if marks else None
            best, wind = (top.mark, top.wind) if top else (None, None)
        if best is None:
            continue                                   # пока ни одной удачной попытки: очков нет
        out[(item.pk, index)] = CombinedPart(index=index, code=code, result_value=best,
                                             wind=wind if has_wind(code, indoor) else None)
    return out


def live_standings(event, items: list | None = None) -> dict | None:
    """Промежуточный протокол для онлайна: утверждённые результаты видов и то, что пришло из Lynx сейчас.
    После каждой попытки или забега сумма очков и место пересчитываются. None — видов ещё нет."""
    codes = program(event)
    if not codes:
        return None
    items = items if items is not None else items_of(event)
    saved = parts_by_item(items)
    by_bib = {i.entry_row.bib: i for i in items if i.entry_row.bib}
    live = _live_marks(event, codes, by_bib)
    n = len(codes)
    rows, cells = {}, {}
    for item in items:
        pts, row = [], []
        for index in range(1, n + 1):
            part = saved.get(item.pk, {}).get(index)
            is_live = part is None and (item.pk, index) in live
            part = part or live.get((item.pk, index))
            if part is not None:
                part.result = display(part)
            p = part_points(event.sex, part) if part else None
            pts.append(p)
            wind = part.wind if part is not None and not part.status else None
            row.append({"part": part, "points": p, "live": is_live,
                        "wind": "" if wind is None else (f"{wind:+.1f}" if wind else "0.0")})
        rows[item.pk], cells[item.pk] = pts, row
    if not any(c["part"] for row in cells.values() for c in row):
        return None
    standing = tables.standings(rows, n)
    done = max(i for row in cells.values() for i, c in enumerate(row, 1) if c["part"])
    out = []
    for item in items:
        s = standing[item.pk]
        for i, c in enumerate(cells[item.pk]):
            c["total"], c["place"] = s.totals[i], s.places[i]
        last = next((i for i in range(n - 1, -1, -1) if s.totals[i] is not None), None)
        out.append({"item": item, "cells": cells[item.pk], "total": s.totals[last] if last is not None else None,
                    "live": any(c["live"] for c in cells[item.pk])})
    # место сейчас — по текущей сумме: попытка в идущем виде сразу двигает спортсмена в таблице
    now = tables.places({r["item"].pk: r["total"] if r["item"].status != "DNF" or r["total"] is None else None
                         for r in out})
    for r in out:
        r["place"] = now[r["item"].pk]
    out.sort(key=lambda r: (r["place"] is None, r["place"] or 0, -(r["total"] or 0), r["item"].entry_row.bib or 0))
    return {"names": part_names(codes), "rows": out, "done": done, "n": n,
            "live": any(r["live"] for r in out)}
