"""Переход в следующий круг: кто проходит из забегов (по месту и по времени) и из квалификации (по лучшим результатам).
Правила World Athletics TR 20: в следующий круг идут первые N каждого забега по месту и ещё q лучших по результату
из остальных; дорожки в новом круге по жребию группами TR 20.4 по результатам прошлого круга."""

from __future__ import annotations

import random
from datetime import timedelta
from decimal import Decimal

from django.db import transaction

from apps.competitions.models import CompetitionEvent

from ..models import Heat, HeatEntry
from .seeding import Starter, plan_event

TECH = ("jump_h", "jump_v", "throw")
FINAL_SIZE_FIELD = 12


def default_advance(heat_count: int, lanes: int | None) -> tuple[int, int]:
    """Предложение по умолчанию: заполнить следующий круг до числа дорожек: N по месту и q по времени."""
    target = lanes or 8
    by_place = max(1, target // max(heat_count, 1))
    return by_place, max(0, target - by_place * heat_count)


def pick_qualifiers(rows: list[dict], by_place: int, by_time: int, lower_is_better: bool) -> list[dict]:
    """rows: {heat, place, value, status, key}. Проходят первые by_place каждого забега и by_time лучших из остальных.
    Спортсмены со статусом (DNS, DNF, DQ, NM) и без результата не проходят."""
    ok = [r for r in rows if not r["status"] and r["value"] is not None]
    chosen = [r for r in ok if r["place"] is not None and r["place"] <= by_place]
    rest = [r for r in ok if r not in chosen]
    rest.sort(key=lambda r: r["value"], reverse=not lower_is_better)
    return chosen + rest[:by_time]


def pick_best(rows: list[dict], count: int, lower_is_better: bool) -> list[dict]:
    """Из квалификации: count лучших по результату."""
    ok = [r for r in rows if not r["status"] and r["value"] is not None]
    ok.sort(key=lambda r: r["value"], reverse=not lower_is_better)
    return ok[:count]


def last_round(event: CompetitionEvent) -> int | None:
    rounds = list(event.heats.values_list("round", flat=True))
    return max(rounds) if rounds else None


def next_round_options(event: CompetitionEvent) -> list[tuple[int, str]]:
    """Какие круги можно создать после последнего."""
    last = last_round(event)
    if last is None or last == Heat.Round.FINAL:
        return []
    if event.discipline.group in TECH:
        return [(Heat.Round.FINAL, "Финал")]
    if last == Heat.Round.HEATS:
        return [(Heat.Round.SEMI, "Полуфинал"), (Heat.Round.FINAL, "Финал")]
    return [(Heat.Round.FINAL, "Финал")]


@transaction.atomic
def build_next_round(event: CompetitionEvent, to_round: int, *, by_place: int, by_time: int,
                     rng: random.Random | None = None) -> int:
    """Создаёт следующий круг из результатов последнего. Возвращает число прошедших."""
    from .start_lists import default_lanes, default_per_heat

    rng = rng or random.Random()
    last = last_round(event)
    if last is None or to_round <= last:
        raise ValueError("круг уже сформирован")
    discipline = event.discipline
    lower = discipline.lower_is_better
    items = list(HeatEntry.objects.filter(heat__event=event, heat__round=last).select_related("entry_row", "heat"))
    rows = [{"item": i, "heat": i.heat_id, "place": i.place, "value": i.result_value, "status": i.status} for i in items]
    if discipline.group in TECH:
        chosen = pick_best(rows, by_place, lower)
    else:
        chosen = pick_qualifiers(rows, by_place, by_time, lower)
    if not chosen:
        return 0
    lanes = event.lanes or default_lanes(event)
    per_heat = event.per_heat or default_per_heat(event)
    starters = [Starter(key=r["item"].entry_row_id, seed=r["value"], athlete_id=r["item"].athlete_id) for r in chosen]
    by_row = {r["item"].entry_row_id: r["item"] for r in chosen}
    plans = plan_event(starters, lower_is_better=lower, lanes=lanes, per_heat=per_heat, rng=rng)
    if to_round == Heat.Round.FINAL and len(plans) > 1:
        raise ValueError("в финале больше одного забега: уменьшите число прошедших")
    event.multi_round = True
    event.save(update_fields=["multi_round"])
    previous = max((h.start_at for h in event.heats.all() if h.start_at), default=None)
    base = previous + timedelta(hours=1) if previous else None          # время секретарь поправит
    for plan in plans:
        start_at = base + timedelta(minutes=event.heat_interval * (plan.number - 1)) if base else None
        heat = Heat.objects.create(event=event, round=to_round, number=plan.number, start_at=start_at)
        HeatEntry.objects.bulk_create([
            HeatEntry(heat=heat, entry_row_id=key, athlete_id=by_row[key].athlete_id, position=position)
            for key, position in plan.positions.items()])
    return len(chosen)


def advance_text(event) -> str:
    """Как выходят дальше, печатается в стартовом протоколе первого круга: «Первые 2 из каждого забега (Q) и 2 по времени (q)»."""
    if not event.multi_round or event.advance_place is None:
        return ""
    first = min((h.round for h in event.heats.all()), default=None)
    if first is None or first == Heat.Round.FINAL:
        return ""
    if event.discipline.group in TECH:
        return f"В финал выходят {event.advance_place} лучших по результату"
    text = f"Первые {event.advance_place} из каждого забега (Q)"
    if event.advance_time:
        text += f" и {event.advance_time} лучших по времени (q)"
    return text + " выходят в следующий круг"


def first_round_name(event) -> str:
    """Название круга в заголовке стартового протокола, только у видов с несколькими кругами."""
    if not event.multi_round:
        return ""
    first = min((h.round for h in event.heats.all()), default=None)
    if first is None:
        return ""
    if event.discipline.group in TECH:
        return "Квалификация" if first != Heat.Round.FINAL else "Финал"
    return {Heat.Round.HEATS: "Предварительные забеги", Heat.Round.SEMI: "Полуфинал", Heat.Round.FINAL: "Финал"}[first]
