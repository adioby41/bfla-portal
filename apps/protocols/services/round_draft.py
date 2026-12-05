"""Черновик финала (следующего круга) у оператора: формируется по правилам выхода, оператор сверяет его
с секретарём, меняет дорожки, добавляет запасных из забегов и публикует. До публикации черновик не виден
ни на сайте, ни в протоколах, ни в Lynx.

Чистые функции (apply_form, check, free_position) работают со списком забегов черновика:
[{"round", "number", "name", "start", "lanes": [{"row", "athlete", "pos", "qual"}]}]."""

from __future__ import annotations

import random
from datetime import datetime

from django.db import transaction
from django.utils import timezone

from apps.competitions.models import CompetitionEvent

from ..models import Heat, HeatEntry, RoundDraft
from . import advance


def target_round(event: CompetitionEvent) -> int | None:
    """Какой круг следующий по правилам выхода; None, если правил нет или круг уже создан."""
    last = advance.last_round(event)
    if last is None:
        return None
    ahead = [advance.DEST_ROUND[t["dest"]] for t in advance.rules(event) if advance.DEST_ROUND[t["dest"]] > last]
    return min(ahead) if ahead else None


def current(event: CompetitionEvent) -> RoundDraft | None:
    """Неопубликованный черновик вида."""
    return event.round_drafts.filter(published_at__isnull=True).order_by("-round").first()


def lanes_of(event: CompetitionEvent) -> int | None:
    from .start_lists import default_lanes

    if event.discipline.group in advance.TECH:
        return None
    return event.lanes or default_lanes(event)


def _serialize(plan: list[dict]) -> list[dict]:
    out = []
    for h in plan:
        start = timezone.localtime(h["start_at"]).isoformat() if h["start_at"] else ""
        lanes = sorted(({"row": key, "athlete": h["athletes"][key], "pos": pos, "qual": h["qual"].get(key, "")}
                        for key, pos in h["positions"].items()), key=lambda r: r["pos"])
        out.append({"round": h["round"], "number": h["number"], "name": h["name"], "start": start, "lanes": lanes})
    return out


@transaction.atomic
def create(event: CompetitionEvent, who: str, rng: random.Random | None = None) -> RoundDraft:
    """Черновик по правилам выхода. Прежний неопубликованный черновик того же круга заменяется."""
    to_round = target_round(event)
    if to_round is None:
        raise ValueError("Следующий круг уже сформирован или для него нет правил выхода. Правила задаёт секретарь.")
    tied: list[int] = []
    plan = advance.plan_from_rules(event, rng, tied=tied)
    if not plan:
        raise ValueError("Никто не проходит: сначала внесите результаты прошлого круга.")
    for h in plan:                                  # без времени в правилах: день вида, время поправит оператор
        h["start_at"] = h["start_at"] or event.start_at
    heats = _serialize(plan)
    heats[0]["tied"] = tied              # равные на последнем месте: в черновик не ставятся, решает жребий
    draft, _ = RoundDraft.objects.update_or_create(
        event=event, round=heats[0]["round"],
        defaults={"heats": heats, "updated_by": who, "published_at": None, "published_by": ""})
    return draft


def free_position(heat: dict, lanes: int | None) -> int:
    taken = {r["pos"] for r in heat["lanes"]}
    for pos in range(1, (lanes or len(taken) + 1) + 1):
        if pos not in taken:
            return pos
    return max(taken, default=0) + 1


def _int(value) -> int | None:
    value = str(value or "").strip()
    return int(value) if value.isdecimal() else None


def apply_form(heats: list[dict], data, *, lanes: int | None, previous: dict[int, dict]) -> list[dict]:
    """Правки оператора из формы: pos-<строка> дорожка, heat-<строка> номер забега, drop-<строка> убрать,
    start-<номер забега> время ЧЧ:ММ, add = строка из прошлого круга в запас → в финал (add_heat, add_pos).
    previous: {строка: {"athlete": id, ...}} участники прошлого круга, из них можно добавлять."""
    heats = [{**h, "lanes": [dict(r) for r in h["lanes"]]} for h in heats]          # "tied" переносится как есть
    by_number = {h["number"]: h for h in heats}
    moved = []
    for h in heats:
        keep = []
        for r in h["lanes"]:
            row = r["row"]
            if data.get(f"drop-{row}"):
                continue
            pos = _int(data.get(f"pos-{row}"))
            if pos:
                r["pos"] = pos
            target = _int(data.get(f"heat-{row}"))
            if target and target != h["number"] and target in by_number:
                moved.append((target, r))
                continue
            keep.append(r)
        h["lanes"] = keep
        clock = str(data.get(f"start-{h['number']}", "")).strip()
        if clock and h.get("start"):
            try:
                hh, mm = (int(x) for x in clock.split(":")[:2])
                day = datetime.fromisoformat(h["start"])
                h["start"] = day.replace(hour=hh, minute=mm, second=0).isoformat()
            except ValueError:
                pass
    for target, r in moved:
        by_number[target]["lanes"].append(r)
    add = _int(data.get("add"))
    in_draft = {r["row"] for h in heats for r in h["lanes"]}
    if add and add in previous and add not in in_draft and heats:
        heat = by_number.get(_int(data.get("add_heat")) or 0, heats[0])
        pos = _int(data.get("add_pos")) or free_position(heat, lanes)
        heat["lanes"].append({"row": add, "athlete": previous[add]["athlete"], "pos": pos, "qual": ""})
    for h in heats:
        h["lanes"].sort(key=lambda r: (r["pos"], r["row"]))
    return heats


def check(heats: list[dict], *, lanes: int | None, previous: dict[int, dict]) -> tuple[list[str], dict[int, list[str]]]:
    """Ошибки (публиковать нельзя) и предупреждения по строкам. previous: {строка: {"status", "value", "name"}}."""
    errors: list[str] = []
    notes: dict[int, list[str]] = {}
    seen: dict[int, int] = {}
    word = "Дорожка" if lanes else "Номер по порядку"
    for h in heats:
        title = h.get("name") or f"забег {h['number']}"
        if not h["lanes"]:
            errors.append(f"В «{title}» никого нет: уберите забег или добавьте участников.")
        by_pos: dict[int, list[int]] = {}
        for r in h["lanes"]:
            by_pos.setdefault(r["pos"], []).append(r["row"])
            if r["pos"] < 1 or (lanes and r["pos"] > lanes):
                errors.append(f"{word} {r['pos']} в «{title}»: на стадионе дорожки 1–{lanes}." if lanes
                              else f"{word} {r['pos']} в «{title}» должен быть больше нуля.")
            if r["row"] in seen:
                errors.append(f"{previous.get(r['row'], {}).get('name', 'Спортсмен')} стоит в двух забегах.")
            seen[r["row"]] = h["number"]
            info = previous.get(r["row"])
            own = notes.setdefault(r["row"], [])
            if info is None:
                own.append("не бежал прошлый круг")
            elif info.get("status"):
                own.append(f"в прошлом круге {info['status']}")
            elif info.get("value") is None:
                own.append("нет результата в прошлом круге")
            if not r.get("qual"):
                own.append("добавлен вручную, по правилам не проходит")
        for pos, rows in by_pos.items():
            if len(rows) > 1:
                names = ", ".join(previous.get(x, {}).get("name", "?") for x in rows)
                errors.append(f"{word} {pos} в «{title}» занята дважды: {names}.")
        if lanes and len(h["lanes"]) > lanes:
            errors.append(f"В «{title}» {len(h['lanes'])} человек, а дорожек {lanes}.")
    return errors, {k: v for k, v in notes.items() if v}


def previous_round(event: CompetitionEvent, draft_round: int) -> dict[int, dict]:
    """Участники последнего круга перед черновиком: {строка: {...}} с результатом и местом."""
    last = max((r for r in event.heats.values_list("round", flat=True) if r < draft_round), default=None)
    if last is None:
        return {}
    items = (HeatEntry.objects.filter(heat__event=event, heat__round=last)
             .select_related("heat", "athlete", "entry_row"))
    return {i.entry_row_id: {"athlete": i.athlete_id, "status": i.status, "value": i.result_value,
                             "result": i.result, "place": i.place, "heat": i.heat.number,
                             "name": i.athlete.full_name, "bib": i.entry_row.bib, "item": i} for i in items}


def reserve(previous: dict[int, dict], heats: list[dict], lower_is_better: bool) -> list[dict]:
    """Кто из прошлого круга не попал в черновик: сначала с результатом по лучшему, потом без результата."""
    in_draft = {r["row"] for h in heats for r in h["lanes"]}
    rest = [dict(v, row=k) for k, v in previous.items() if k not in in_draft]
    ok = sorted((r for r in rest if not r["status"] and r["value"] is not None),
                key=lambda r: r["value"], reverse=not lower_is_better)
    return ok + [r for r in rest if r["status"] or r["value"] is None]


@transaction.atomic
def publish(event: CompetitionEvent, draft: RoundDraft, who: str) -> int:
    """Черновик становится кругом: забеги и дорожки на сайте, в протоколах и в lynx.evt."""
    draft = RoundDraft.objects.select_for_update().get(pk=draft.pk)
    if draft.published_at:
        raise ValueError("Этот черновик уже опубликован.")
    if event.heats.filter(round__gte=draft.round).exists():
        raise ValueError("Этот круг уже сформирован (секретарём или другим оператором). Черновик устарел.")
    previous = previous_round(event, draft.round)
    errors, _ = check(draft.heats, lanes=lanes_of(event), previous=previous)
    if errors:
        raise ValueError(" ".join(errors))
    heats = []
    for n, h in enumerate((h for h in draft.heats if h["lanes"]), start=1):
        start_at = datetime.fromisoformat(h["start"]) if h.get("start") else None
        heats.append({"round": draft.round, "number": n, "name": h.get("name", ""), "start_at": start_at,
                      "positions": {r["row"]: r["pos"] for r in h["lanes"]},
                      "athletes": {r["row"]: previous[r["row"]]["athlete"] if r["row"] in previous else r["athlete"]
                                   for r in h["lanes"]}})
    total = advance.write_round(event, heats)
    draft.published_at = timezone.now()
    draft.published_by = who
    draft.save(update_fields=["published_at", "published_by"])
    return total


def start_clock(heat: dict) -> str:
    if not heat.get("start"):
        return ""
    value = datetime.fromisoformat(heat["start"])
    return timezone.localtime(value).strftime("%H:%M") if timezone.is_aware(value) else value.strftime("%H:%M")

