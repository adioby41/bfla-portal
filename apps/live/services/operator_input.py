"""Ввод результатов с телефона или планшета: оператор на секторе (по PIN) или секретарь.

Пишется тем же разбором, что и большой экран секретаря (results_apply.read_post), поэтому правила одни:
округление времени, места, разряды, рекорды. Каждое поле сохраняется само, как только оператор уходит из ячейки:
приходит одно поле (время одного бегуна, одна попытка, клетка высоты), остальное в записи остаётся как было,
поэтому два оператора на разных попытках друг другу не мешают."""

from __future__ import annotations

from decimal import Decimal, InvalidOperation

from apps.lynx.services import push
from apps.protocols.models import Heat, HeatEntry
from apps.protocols.services import results as rules
from apps.protocols.services import results_apply

TRACK = ("run", "hurdles", "steeple", "walk", "relay")
HORIZONTAL = ("jump_h", "throw")
VERTICAL_CELLS = ["", "O", "XO", "XXO", "X", "XX", "XXX", "-", "X-", "XX-", "r", "Xr", "XXr"]
HJ_BUTTONS = ("O", "X", "-", "r")


class Locked(Exception):
    """Круг утверждён секретарём: оператор его больше не меняет."""


class InputError(ValueError):
    """Ввод не принят: текст показывается оператору."""


def round_locked(event, round_no: int) -> bool:
    from apps.live.services.board import is_round_official

    return is_round_official(event, round_no)


def wind_needed(event) -> bool:
    d = event.discipline
    return not event.competition.is_indoor and rules.wind_affects(d.group, d.distance_m)


def shown_time(item: HeatEntry) -> str:
    return (item.result or "").replace("*", "") if item.result_value is not None else ""


def _base(item: HeatEntry, posted) -> dict:
    key = item.pk
    status = posted.get(f"status-{key}", item.status)
    return {f"status-{key}": status, f"snote-{key}": item.status_note if status else "",
            f"void-{key}": item.void_reason}


def save_heat(event, heat: Heat, posted) -> list[HeatEntry]:
    """Бег: время или статус участника забега, ветер забега. Пришедшее поле меняется, остальные как были."""
    if round_locked(event, heat.round):
        raise Locked
    data: dict = {}
    items = list(heat.entries.all())
    for item in items:
        key = item.pk
        data.update(_base(item, posted))
        data[f"time-{key}"] = posted.get(f"time-{key}", shown_time(item))
        data[f"react-{key}"] = "" if item.reaction is None else str(item.reaction)
    wind_now = next((i.wind for i in items if i.wind is not None), None)
    data[f"wind-h{heat.pk}"] = posted.get(f"wind-h{heat.pk}", "" if wind_now is None else str(wind_now))
    if any(i.manual for i in items):
        data[f"hand-h{heat.pk}"] = "1"
    return _apply(event, data)


def save_item(event, item: HeatEntry, posted) -> list[HeatEntry]:
    """Техника: попытка спортсмена (длина, тройной, метания) или клетка высоты (высота, шест), или статус."""
    if round_locked(event, item.heat.round):
        raise Locked
    group = event.discipline.group
    key = item.pk
    data = _base(item, posted)
    if group == "jump_v":
        cells = item.attempts if isinstance(item.attempts, dict) else {}
        heights = set(cells) | set(event_heights(event))
        data["heights"] = " ".join(sorted(heights, key=Decimal))
        for h in heights:
            data[f"h-{key}-{h}"] = posted.get(f"h-{key}-{h}", cells.get(h, ""))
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


def _apply(event, data: dict) -> list[HeatEntry]:
    conflicts: list[HeatEntry] = []
    results_apply.read_post(event, data, conflicts)
    results_apply.recompute_event(event)
    push.notify(event.competition_id, {"t": "tables"})
    return conflicts


# --- длина, тройной, метания: текущая попытка ----------------------------------------------------------------

def attempt_done(slot: dict) -> bool:
    return bool((slot.get("m") or "").strip())


def current_attempt(item: HeatEntry, finalists: set | None) -> int | None:
    """Какую попытку спортсмен делает сейчас: первая пустая. Попытки 4-6 только у финалистов, когда у всех
    по три попытки. Статус (DNS, NM) или все попытки сделаны: None."""
    if item.status:
        return None
    attempts = item.attempts if isinstance(item.attempts, list) else []
    limit = 6 if finalists is not None and item.pk in finalists else 3
    for n in range(1, limit + 1):
        slot = attempts[n - 1] if n <= len(attempts) and isinstance(attempts[n - 1], dict) else {}
        if not attempt_done(slot):
            return n
    return None


# --- высота и шест ---------------------------------------------------------------------------------------------

def event_heights(event) -> list[str]:
    """Высоты вида: подъём из программы и всё, что уже введено."""
    stored = {h for i in HeatEntry.objects.filter(heat__event=event) if isinstance(i.attempts, dict)
              for h in i.attempts}
    return sorted(stored | set(results_apply.clean_heights(event.bar_heights)), key=Decimal)


def parse_height(text: str) -> str | None:
    """Высота с телефона: «1.95», «1,95», «195» (сантиметры), «95» → 1.95 нельзя: две цифры это 0.95 м ниже планки?
    Как на основном экране: две-три цифры без точки — сантиметры (95 → 0.95, 195 → 1.95, 208 → 2.08)."""
    text = (text or "").strip().replace(",", ".")
    try:
        if text.isdecimal() and 2 <= len(text) <= 3:
            value = Decimal(text) / 100
        else:
            value = Decimal(text)
    except InvalidOperation:
        return None
    if not (Decimal("0.3") <= value <= Decimal("7")):
        return None
    return f"{value.quantize(Decimal('0.01')):.2f}"


def add_height(event, text: str) -> str:
    height = parse_height(text)
    if height is None:
        raise InputError("Высота не понята: введите 1.95 или 195.")
    heights = set(results_apply.clean_heights(event.bar_heights)) | {height}
    event.bar_heights = " ".join(sorted(heights, key=Decimal))
    event.save(update_fields=["bar_heights"])
    return height


def remove_height(event, height: str) -> None:
    used = any(isinstance(i.attempts, dict) and i.attempts.get(height)
               for i in HeatEntry.objects.filter(heat__event=event))
    if used:
        raise InputError(f"На высоте {height} уже есть попытки: сначала сотрите их у спортсменов.")
    heights = [h for h in results_apply.clean_heights(event.bar_heights) if h != height]
    event.bar_heights = " ".join(heights)
    event.save(update_fields=["bar_heights"])


def out_of_competition(cells: dict) -> bool:
    """Выбыл: три неудачи подряд (пропуски не прерывают серию) или отказался (r)."""
    line = "".join(cells[h] for h in sorted(cells, key=Decimal)).replace("-", "")
    return "r" in line or line.endswith("XXX")


def cell_finished(cell: str) -> bool:
    """На этой высоте спортсмен закончил: взял, пропустил, три неудачи или отказался."""
    return bool(cell) and (cell.endswith("O") or cell.endswith("-") or cell.endswith("r") or cell.count("X") >= 3)


def next_cell(cell: str, mark: str) -> str:
    """Нажатие кнопки: O, X, - или r дописывается к клетке; «back» стирает последнюю отметку."""
    if mark == "back":
        return cell[:-1]
    if cell_finished(cell):
        raise InputError("На этой высоте попытки уже закончены: сотрите последнюю отметку (⌫), если ошибка.")
    if mark not in HJ_BUTTONS:
        raise InputError("Неизвестная отметка.")
    return cell + mark


def current_height(heights: list[str], items) -> str | None:
    """Высота, на которой сейчас прыгают: самая низкая, где у кого-то из оставшихся попытки не закончены."""
    for h in heights:
        for item in items:
            cells = item.attempts if isinstance(item.attempts, dict) else {}
            if item.status or out_of_competition({k: v for k, v in cells.items() if Decimal(k) < Decimal(h)}):
                continue
            if not cell_finished(cells.get(h, "")):
                return h
    return heights[-1] if heights else None
