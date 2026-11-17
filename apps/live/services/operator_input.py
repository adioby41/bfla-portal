"""Ввод результатов с телефона или планшета: оператор на секторе (по PIN) или секретарь.

Пишется тем же разбором, что и большой экран секретаря (results_apply.read_post), поэтому правила одни:
округление времени, места, разряды, рекорды. Оператор присылает только своё (время и статус в забеге, попытки
одного спортсмена), остальные поля записи (реакция из Lynx, снятые очки, ручной хронометраж) остаются как были."""

from __future__ import annotations

from decimal import Decimal

from apps.lynx.services import push
from apps.protocols.models import Heat, HeatEntry
from apps.protocols.services import results as rules
from apps.protocols.services import results_apply

TRACK = ("run", "hurdles", "steeple", "walk", "relay")
HORIZONTAL = ("jump_h", "throw")
VERTICAL_CELLS = ["", "O", "XO", "XXO", "X", "XX", "XXX", "-", "X-", "XX-"]


class Locked(Exception):
    """Круг утверждён секретарём: оператор его больше не меняет."""


def round_locked(event, round_no: int) -> bool:
    from apps.live.services.board import is_round_official

    return is_round_official(event, round_no)


def wind_needed(event) -> bool:
    d = event.discipline
    return not event.competition.is_indoor and rules.wind_affects(d.group, d.distance_m)


def shown_time(item: HeatEntry) -> str:
    return (item.result or "").replace("*", "") if item.result_value is not None else ""


def _base(item: HeatEntry, posted, status_default: str) -> dict:
    key = item.pk
    status = posted.get(f"status-{key}", status_default)
    return {
        f"seen-{key}": posted.get(f"seen-{key}", ""),
        f"status-{key}": status,
        f"snote-{key}": item.status_note if status else "",
        f"void-{key}": item.void_reason,
    }


def save_heat(event, heat: Heat, posted) -> list[HeatEntry]:
    """Бег: время и статус всех участников забега, ветер забега. Возвращает записи, изменённые кем-то ещё
    после открытия страницы: их не перезаписываем."""
    if round_locked(event, heat.round):
        raise Locked
    data: dict = {}
    items = list(heat.entries.all())
    for item in items:
        key = item.pk
        data.update(_base(item, posted, item.status))
        data[f"time-{key}"] = posted.get(f"time-{key}", shown_time(item))
        data[f"react-{key}"] = "" if item.reaction is None else str(item.reaction)
    wind_now = next((i.wind for i in items if i.wind is not None), None)
    data[f"wind-h{heat.pk}"] = posted.get(f"wind-h{heat.pk}", "" if wind_now is None else str(wind_now))
    if any(i.manual for i in items):
        data[f"hand-h{heat.pk}"] = "1"
    return _apply(event, data)


def save_item(event, item: HeatEntry, posted) -> list[HeatEntry]:
    """Техника: попытки одного спортсмена (длина, тройной, метания) или его клетки высот (высота, шест)."""
    if round_locked(event, item.heat.round):
        raise Locked
    group = event.discipline.group
    key = item.pk
    data = _base(item, posted, item.status)
    if group == "jump_v":
        have = set(item.attempts or {}) if isinstance(item.attempts, dict) else set()
        heights = set(results_apply.clean_heights(posted.get("heights", ""))) | have | set(event_heights(event))
        data["heights"] = " ".join(sorted(heights, key=Decimal))
        for h in heights:
            data[f"h-{key}-{h}"] = posted.get(f"h-{key}-{h}", (item.attempts or {}).get(h, "") if have else "")
    else:
        old = item.attempts if isinstance(item.attempts, list) else []
        for n in range(1, 7):
            prev = old[n - 1] if n <= len(old) and isinstance(old[n - 1], dict) else {}
            data[f"m-{key}-{n}"] = normalize_mark(posted.get(f"m-{key}-{n}", prev.get("m", "")))
            data[f"w-{key}-{n}"] = posted.get(f"w-{key}-{n}", prev.get("w", ""))
    return _apply(event, data)


def normalize_mark(text: str) -> str:
    """Попытка с телефона: «7,45» → «7.45», «х» (кириллица) → «X», «—» → «-»."""
    text = (text or "").strip()
    if text.upper() in ("X", "Х"):
        return "X"
    if text in ("-", "–", "—"):
        return "-"
    return text.replace(",", ".")


def event_heights(event) -> list[str]:
    """Высоты вида: подъём из программы и всё, что уже введено."""
    stored = {h for i in HeatEntry.objects.filter(heat__event=event) if isinstance(i.attempts, dict)
              for h in i.attempts}
    return sorted(stored | set(results_apply.clean_heights(event.bar_heights)), key=Decimal)


def _apply(event, data: dict) -> list[HeatEntry]:
    conflicts: list[HeatEntry] = []
    results_apply.read_post(event, data, conflicts)
    results_apply.recompute_event(event)
    push.notify(event.competition_id, {"t": "tables"})
    return conflicts
