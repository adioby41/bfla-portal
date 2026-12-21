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


def heat_places(items) -> dict[int, int]:
    """Места внутри одного забега по введённому времени (равное время — одно место). Без времени и со статусом
    (DNS, DNF, DQ) места нет. Оператору нужно место в забеге, а не общее по кругу."""
    timed = sorted((i for i in items if i.result_value is not None and not i.status), key=lambda i: i.result_value)
    places = {}
    for n, item in enumerate(timed, 1):
        prev = timed[n - 2] if n > 1 else None
        places[item.pk] = places[prev.pk] if prev is not None and prev.result_value == item.result_value else n
    return places


def shown_time(item: HeatEntry) -> str:
    return (item.result or "").replace("*", "") if item.result_value is not None else ""


def _started(group: str, item: HeatEntry) -> bool:
    """Есть хоть одна отметка попытки (техника)."""
    if group == "jump_v":
        cells = item.attempts if isinstance(item.attempts, dict) else {}
        return any(c.replace("-", "") for c in cells.values())
    attempts = item.attempts if isinstance(item.attempts, list) else []
    return any(isinstance(a, dict) and (a.get("m") or "").strip() for a in attempts)


def _has_mark(group: str, item: HeatEntry) -> bool:
    """Есть результат: время в беге, удачная попытка в технике, взятая высота в высоте и шесте."""
    if group in TRACK:
        return item.result_value is not None
    if group == "jump_v":
        cells = item.attempts if isinstance(item.attempts, dict) else {}
        return any("O" in c.upper() for c in cells.values())
    attempts = item.attempts if isinstance(item.attempts, list) else []
    return bool(results_apply._valid_marks(HeatEntry(attempts=[a for a in attempts if isinstance(a, dict)])))


def allowed_statuses(group: str, item: HeatEntry, has_result: bool | None = None) -> list[str]:
    """Какие статусы можно поставить. С результатом — только DQ (дисквалификация бывает и после финиша);
    бег — DNS, DNF, DQ; техника — DNS (пока нет попыток), NM, DQ. Текущий статус всегда в списке."""
    if has_result is None:
        has_result = _has_mark(group, item)
    if has_result:
        codes = ["", "DQ"]
    elif group in TRACK:
        codes = ["", "DNS", "DNF", "DQ"]
    elif _started(group, item):
        codes = ["", "NM", "DQ"]
    else:
        codes = ["", "DNS", "NM", "DQ"]
    if item.status and item.status not in codes:
        codes.append(item.status)
    return codes


def _check_status(group: str, item: HeatEntry, posted, has_result: bool | None = None) -> None:
    status = posted.get(f"status-{item.pk}")
    if status is None or status == item.status:
        return
    if status not in allowed_statuses(group, item, has_result):
        if has_result if has_result is not None else _has_mark(group, item):
            raise InputError(f"У спортсмена есть результат: {status} поставить нельзя (можно только DQ). "
                             "Если результат ошибочный, сначала сотрите его.")
        raise InputError(f"{status} в этом виде поставить нельзя.")


# статусы «без результата»: ввод времени или попытки их снимает (DQ остаётся: дисквалифицируют и с результатом)
CLEARED_BY_INPUT = ("DNS", "DNF", "NM")


def _entered(item: HeatEntry, posted) -> bool:
    """Оператор ввёл время, попытку или отметку на высоте этому спортсмену."""
    key = item.pk
    prefixes = (f"time-{key}", f"m-{key}-", f"h-{key}-", f"jo-{key}")
    return any(name.startswith(prefixes) and (value or "").strip() for name, value in posted.items())


def _base(item: HeatEntry, posted) -> dict:
    key = item.pk
    status = posted.get(f"status-{key}", item.status)
    if f"status-{key}" not in posted and status in CLEARED_BY_INPUT and _entered(item, posted):
        status = ""
    return {f"status-{key}": status, f"snote-{key}": item.status_note if status else "",
            f"void-{key}": item.void_reason}


def save_heat(event, heat: Heat, posted) -> list[HeatEntry]:
    """Бег: время или статус участника забега, ветер забега. Пришедшее поле меняется, остальные как были.

    Оператор вводит быстро (Enter → следующая дорожка), и сохранения одного забега идут на сервер одновременно.
    Поэтому записи читаются заново и пишутся только участники, чьё поле пришло:
    иначе параллельный запрос перезаписывал соседей старыми (пустыми) значениями."""
    if round_locked(event, heat.round):
        raise Locked
    items = list(HeatEntry.objects.filter(heat=heat))
    wind_key = f"wind-h{heat.pk}"
    if wind_key not in posted:
        # ветер забега пишется во все записи; без него трогаем только тех, чьё поле пришло
        items = [i for i in items if f"time-{i.pk}" in posted or f"status-{i.pk}" in posted]
    data: dict = {}
    for item in items:
        key = item.pk
        _check_status(event.discipline.group, item, posted,
                      bool(posted.get(f"time-{key}", shown_time(item)).strip()))
        data.update(_base(item, posted))
        data[f"time-{key}"] = posted.get(f"time-{key}", shown_time(item))
        data[f"react-{key}"] = "" if item.reaction is None else str(item.reaction)
    all_items = list(HeatEntry.objects.filter(heat=heat))
    wind_now = next((i.wind for i in all_items if i.wind is not None), None)
    data[wind_key] = posted.get(wind_key, "" if wind_now is None else str(wind_now))
    if any(i.manual for i in all_items):
        data[f"hand-h{heat.pk}"] = "1"
    return _apply(event, data)


def save_item(event, item: HeatEntry, posted) -> list[HeatEntry]:
    """Техника: попытка спортсмена (длина, тройной, метания) или клетка высоты (высота, шест), или статус."""
    if round_locked(event, item.heat.round):
        raise Locked
    return _save_item(event, item, posted)


def _save_item(event, item: HeatEntry, posted) -> list[HeatEntry]:
    group = event.discipline.group
    key = item.pk
    _check_status(group, item, posted)
    data = _base(item, posted)
    if group == "jump_v":
        cells = item.attempts if isinstance(item.attempts, dict) else {}
        heights = set(cells) | set(event_heights(event))
        data["heights"] = " ".join(sorted(heights, key=Decimal))
        for h in heights:
            data[f"h-{key}-{h}"] = posted.get(f"h-{key}-{h}", cells.get(h, ""))
        data[f"jo-{key}"] = posted.get(f"jo-{key}", item.jump_off)
    else:
        old = item.attempts if isinstance(item.attempts, list) else []
        for n in range(1, 7):
            prev = old[n - 1] if n <= len(old) and isinstance(old[n - 1], dict) else {}
            data[f"m-{key}-{n}"] = normalize_mark(posted.get(f"m-{key}-{n}", prev.get("m", "")))
            data[f"w-{key}-{n}"] = posted.get(f"w-{key}-{n}", prev.get("w", ""))
    return _apply(event, data)


def normalize_mark(text: str) -> str:
    """Попытка с телефона: «6» → «6.00», «7,45» → «7.45», «х» (кириллица) → «X», «—» → «-»."""
    return results_apply.format_mark(text)


def _apply(event, data: dict) -> list[HeatEntry]:
    conflicts: list[HeatEntry] = []
    results_apply.read_post(event, data, conflicts, keep_thousandths=True)
    results_apply.recompute_event(event)
    push.notify(event.competition_id, {"t": "tables"}, event_id=event.pk)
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


def bar_height(heights: list[str], entries) -> str | None:
    """Высота, на которой сейчас прыгают (чистая функция для оператора и зрителей).

    entries: пары (клетки по высотам, снят ли спортсмен: DNS, DQ, статус). Планка вниз не идёт, поэтому ниже самой
    высокой высоты, где уже была попытка, текущей быть не может: не вышедший на старт или вступающий позже не держит
    её на начальной. Пустая клетка ниже высоты, где у спортсмена уже есть отметка, это пропуск."""
    entries = [(c if isinstance(c, dict) else {}, gone) for c, gone in entries]
    tried = [Decimal(h) for c, _ in entries for h, v in c.items() if v.replace("-", "")]
    floor = max(tried, default=None)
    for h in heights:
        if floor is not None and Decimal(h) < floor:
            continue
        for cells, gone in entries:
            if gone or out_of_competition({k: v for k, v in cells.items() if Decimal(k) < Decimal(h)}):
                continue
            if any(v and Decimal(k) > Decimal(h) for k, v in cells.items()):
                continue                       # уже прыгает выше: эту высоту пропустил
            if not cell_finished(cells.get(h, "")):
                return h
    return None


def current_height(heights: list[str], items) -> str | None:
    """Высота, на которой сейчас прыгают, для оператора; когда попыток больше ни у кого нет, последняя высота."""
    now = bar_height(heights, [(i.attempts, bool(i.status)) for i in items])
    return now or (heights[-1] if heights else None)


# --- перепрыжка за первое место (TR 26.9) -----------------------------------------------------------------------

def jump_off_step(event) -> Decimal:
    """Шаг планки в перепрыжке: высота 2 см, шест 5 см."""
    return Decimal("0.05") if event.discipline.code == "pole-vault" else Decimal("0.02")


def jump_off_needed(items, active) -> list:
    """Кто прыгает перепрыжку: все закончили, на первом месте больше одного (или перепрыжка уже идёт)."""
    if active:
        return []
    started = [i for i in items if i.jump_off]
    tied = [i for i in items if i.place == 1 and i.result_value is not None]
    if len(tied) > 1:
        return tied
    if started:
        # уже решилось: показываем участников перепрыжки, чтобы можно было поправить
        return [i for i in items if i.jump_off or i.place == 1]
    return []


def jump_off_next(event, tied, heights: list[str]) -> str:
    """Следующая высота перепрыжки: первая — следующая по подъёму выше общего результата; потом все не взяли —
    планку вниз на шаг, все взяли — вверх на шаг."""
    step = jump_off_step(event)
    series = [rules.parse_jump_off(i.jump_off) for i in tied]
    done = min((len(s) for s in series), default=0)
    if done == 0:
        best = max((i.result_value for i in tied), default=None)
        above = [h for h in heights if best is not None and Decimal(h) > best]
        value = Decimal(above[0]) if above else (best or Decimal(0)) + step
    else:
        last = [s[done - 1] for s in series]
        height = last[0][0]
        if all(not ok for _, ok in last):
            value = height - step
        elif all(ok for _, ok in last):
            value = height + step
        else:
            return ""                     # кто-то взял, кто-то нет: победитель определён
    return f"{value:.2f}"


def next_jump_off(text: str, height: str, mark: str) -> str:
    """Кнопка перепрыжки: O или X на высоте добавляет попытку, «back» стирает последнюю."""
    attempts = rules.parse_jump_off(text)
    if mark == "back":
        return rules.format_jump_off(attempts[:-1])
    value = parse_height(height)
    if value is None:
        raise InputError("Высота перепрыжки не понята: введите 1.88 или 188.")
    if mark not in ("O", "X"):
        raise InputError("В перепрыжке только O или X.")
    return rules.format_jump_off(attempts + [(Decimal(value), mark == "O")])


def start_height_cells(event, item, text: str) -> dict:
    """Начальная высота спортсмена: все высоты ниже неё — пропуск («-»), если там ещё ничего нет.
    Высоты, которой нет в подъёме, добавляется. Возвращает клетки для сохранения."""
    height = parse_height(text)
    if height is None:
        raise InputError("Начальная высота не понята: введите 1.60 или 160.")
    if height not in event_heights(event):
        add_height(event, height)
    cells = dict(item.attempts) if isinstance(item.attempts, dict) else {}
    lower = [h for h in event_heights(event) if Decimal(h) < Decimal(height)]
    if any(cells.get(h, "").replace("-", "") for h in lower):
        raise InputError("Ниже этой высоты у спортсмена уже есть попытки: исправьте их в «Все высоты».")
    for h in lower:
        cells[h] = "-"
    for h in [h for h in cells if Decimal(h) >= Decimal(height) and cells[h] == "-"]:
        cells[h] = ""                          # начальную высоту опустили: пропуски выше неё снимаем
    return cells


# --- очередь в секторе: кто сейчас, кто готовится, кто следом ---------------------------------------------------

def sector_queue(event, items, heats, now_height: str | None = None) -> list:
    """Порядок выступления на ближайшие попытки (как подсветка «в секторе» у зрителей).

    Длина, тройной, метания: круг попыток — меньше попыток раньше, при равенстве по потоку и порядку; попытки 4-6
    только финалисты, в порядке финала (с 8-го места к 1-му). Высота и шест: на текущей высоте меньше попыток на ней
    раньше, при равенстве по порядку; взявшие, пропустившие и выбывшие не в очереди."""
    queue = []
    number = {h.pk: h.number for h in heats}
    if event.discipline.group == "jump_v":
        if not now_height:
            return []
        for item in items:
            cells = item.attempts if isinstance(item.attempts, dict) else {}
            before = {h: c for h, c in cells.items() if Decimal(h) < Decimal(now_height)}
            cell = cells.get(now_height, "")
            if item.status or out_of_competition(before) or cell_finished(cell):
                continue
            queue.append(((len(cell), number.get(item.heat_id, 0), item.position), item))
    else:
        top = results_apply.top_eight(event, heats)
        final = [i.pk for i in top["order"]] if top and top.get("ready") else None
        for item in items:
            if item.status:
                continue
            attempts = item.attempts if isinstance(item.attempts, list) else []
            made = sum(1 for a in attempts if isinstance(a, dict) and (a.get("m") or "").strip())
            if made < 3:
                queue.append(((made, number.get(item.heat_id, 0), item.position), item))
            elif final is not None and item.pk in final and made < 6:
                queue.append(((made, 0, final.index(item.pk)), item))
    queue.sort(key=lambda q: q[0])
    return [item for _, item in queue]
