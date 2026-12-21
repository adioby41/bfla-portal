"""Ввод результатов секретарём: разбор введённого текста, расчёт результата и мест вида."""

from decimal import Decimal, InvalidOperation

from django.db import transaction

from apps.lynx.services.lif import parse_time
from apps.scoring.services import ranks

from ..models import HeatEntry
from . import results as rules

FIELD_GROUPS = ("jump_h", "throw")
FAIL_MARKS = {"X", "Х", "-", "–", "x", "х"}  # латиница и кириллица


def parse_mark(text: str) -> Decimal | None:
    """«7,65» → 7.65. Пусто, Х и прочерк: результата попытки нет."""
    text = (text or "").strip().replace(",", ".")
    if not text or text in FAIL_MARKS:
        return None
    try:
        value = Decimal(text)
    except InvalidOperation:
        return None
    return value if value > 0 else None


def format_mark(text: str) -> str:
    """Попытка как в протоколе, как бы её ни набрали на телефоне:
    «6» → 6.00, «7,4» → 7.40; три-четыре цифры без точки это сантиметры: «658» → 6.58, «1777» → 17.77,
    «8753» → 87.53; лишние точки и запятые: «5.5.5» → 5.55, «5,6,6» → 5.66; «х» → X, «—» → «-».
    Непонятное оставляем как есть."""
    text = (text or "").strip().replace(" ", "")
    if text.upper() in ("X", "Х"):
        return "X"
    if text in ("-", "–", "—"):
        return "-"
    text = text.replace(",", ".")
    if text.isdecimal() and len(text) in (3, 4):
        text = f"{text[:-2]}.{text[-2:]}"
    parts = text.split(".")
    if len(parts) > 2:
        text = parts[0] + "." + "".join(parts[1:])
    value = parse_mark(text)
    return f"{value.quantize(Decimal('0.01')):.2f}" if value is not None else text


def parse_wind(text: str) -> Decimal | None:
    text = (text or "").strip().replace(",", ".")
    if not text:
        return None
    try:
        return rules.round_wind(Decimal(text))
    except InvalidOperation:
        return None


def clean_heights(text: str) -> list[str]:
    """«1,86 1.91» → ['1.86', '1.91'] по возрастанию, без повторов."""
    values = set()
    for part in (text or "").replace(";", " ").split():
        try:
            values.add(Decimal(part.replace(",", ".")).quantize(Decimal("0.01")))
        except InvalidOperation:
            continue
    return [f"{v:.2f}" for v in sorted(values)]


def normalize_cell(text: str) -> str:
    """Клетка высоты: O, X, прочерк (пропуск) и r (отказался от дальнейших попыток): «хxо» → «XXO», «xR» → «Xr»."""
    table = {"X": "X", "Х": "X", "O": "O", "О": "O", "0": "O", "-": "-", "–": "-", "R": "r", "Р": "r"}
    return "".join(table.get(ch.upper(), "") for ch in (text or ""))


def normalize_time_text(text: str) -> str:
    """Время с телефона, где нет двоеточия: «10,85» → «10.85», «1,45,30» и «1.45.30» → «1:45.30»,
    «1.02.03,4» → «1:02:03.4». С двоеточием оставляем как есть (только запятую в точку)."""
    text = (text or "").strip().replace(" ", "")
    if ":" in text:
        return text.replace(",", ".")
    parts = [p for p in text.replace(",", ".").split(".")]
    if len(parts) <= 2:
        return ".".join(parts)
    return ":".join(parts[:-1]) + "." + parts[-1]


def _vertical_record(item: HeatEntry) -> rules.HeightRecord:
    return rules.HeightRecord({Decimal(h): cell for h, cell in (item.attempts or {}).items() if cell})


def _valid_marks(item: HeatEntry) -> list[tuple[Decimal, Decimal | None]]:
    marks = []
    for attempt in item.attempts or []:
        value = parse_mark(attempt.get("m", ""))
        if value is not None:
            marks.append((value, parse_wind(attempt.get("w", ""))))
    return marks


def display_result(group: str, item: HeatEntry, distance_m: int | None = None, indoor: bool = False) -> str:
    if item.status:
        return item.status
    if item.result_value is None:
        return ""
    if group == "combined":
        return str(int(item.result_value))                   # сумма очков
    if group in ("run", "hurdles", "steeple", "walk", "relay"):
        step = rules.time_step(group, distance_m, item.manual)
        if item.thousandths and step == rules.HUNDREDTH:
            step = Decimal("0.001")                           # ввели с тысячными: так и показываем
        text = rules.format_time(item.result_value, step)
        if item.manual and group in ("run", "hurdles", "steeple", "relay") and step < rules.SECOND:
            text += "*"  # ручной хронометраж
    else:
        text = f"{item.result_value:.2f}"
    if not indoor and rules.wind_affects(group, distance_m) and rules.wind_not_for_records(item.wind) \
            and not text.endswith("*"):
        text += "*"
    return text


def fill_entry(group: str, item: HeatEntry, distance_m: int | None = None, indoor: bool = False) -> None:
    """Результат и ветер записи по введённым данным (время, попытки, высоты)."""
    if item.status:
        item.result_value, item.wind = None, None
    elif group in FIELD_GROUPS:
        marks = _valid_marks(item)
        best = max(marks, key=lambda m: m[0]) if marks else None
        item.result_value = best[0] if best else None
        item.wind = best[1] if (best and group == "jump_h" and not indoor) else None
    elif group == "jump_v":
        best = _vertical_record(item).best()
        # высота, взятая в перепрыжке, идёт спортсмену в результат (TR 26.9)
        taken = [h for h, ok in rules.parse_jump_off(item.jump_off) if ok]
        if best is not None and taken:
            best = max(best, *taken)
        item.result_value = best
    item.result = display_result(group, item, distance_m, indoor)
    if not item.status and item.result_value is None and no_mark(group, item):
        item.result = "NM"          # попытки закончены, ни одной удачной: без результата (статус не ставим —
    item.rank = ""                  # исправленная попытка сама вернёт результат)


def _filled(item: HeatEntry) -> bool:
    return item.result_value is not None or bool(item.status) or bool(item.attempts)


def no_mark(group: str, item: HeatEntry) -> bool:
    """Без результата (NM): длина, тройной, метания — сделаны три попытки и ни одной удачной;
    высота и шест — выбыл (три неудачи подряд или отказ r), не взяв ни одной высоты."""
    if group in FIELD_GROUPS:
        attempts = item.attempts if isinstance(item.attempts, list) else []
        made = [a for a in attempts if isinstance(a, dict) and (a.get("m") or "").strip()]
        return len(made) >= 3 and not _valid_marks(item)
    if group == "jump_v":
        cells = item.attempts if isinstance(item.attempts, dict) else {}
        line = "".join(cells[h] for h in sorted(cells, key=Decimal)).replace("-", "")
        return bool(cells) and _vertical_record(item).best() is None and ("r" in line or line.endswith("XXX"))
    return False


def mark_absent(event, round_no: int) -> int:
    """Утверждение круга: у кого нет ни одной отметки (ни времени, ни попытки, ни статуса), тот не стартовал — DNS."""
    count = 0
    for item in HeatEntry.objects.filter(heat__event=event, heat__round=round_no):
        if not _filled(item):
            item.status = HeatEntry.Status.DNS
            item.save(update_fields=["status"])
            count += 1
    if count:
        recompute_event(event)
    return count


BELARUS_NAMES = ("беларусь", "белоруссия", "республика беларусь")


def is_belarusian(athlete) -> bool:
    """Разряды присваиваются только белорусским спортсменам: иностранцы по принадлежности или гражданству без разряда."""
    region = athlete.region
    if region is not None and region.kind == "country" and region.name.strip().lower() not in BELARUS_NAMES:
        return False
    citizenship = athlete.citizenship
    return citizenship is None or citizenship.name.strip().lower() in BELARUS_NAMES


def _beats_record(event, item, record) -> bool:
    """Результат лучше рекорда Беларуси: рекорд ставится сам (+12 очков в командном зачёте). Попутный ветер больше +2,0
    и иностранцы рекорд не ставят."""
    if record is None or record.value is None or item.status or item.result_value is None:
        return False
    if rules.wind_affects(event.discipline.group, event.discipline.distance_m) and rules.wind_not_for_records(item.wind):
        return False
    if not is_belarusian(item.athlete):
        return False
    lower = event.discipline.lower_is_better
    return item.result_value < record.value if lower else item.result_value > record.value


def _assign_ranks(event, items: list[HeatEntry]) -> None:
    d = event.discipline
    key = ranks.event_key(d.code, d.group, d.distance_m, getattr(d, "short_track", False))
    # Результат с попутным ветром больше +2,0 не идёт в разряды (как и в рекорды)
    illegal_wind = rules.wind_affects(d.group, d.distance_m) and not event.competition.is_indoor
    # Снаряд или барьеры не своей группы (поле «вес снаряда» вида) — нормы группы этого снаряда
    category = ranks.implement_category(key, event.sex, event.implement) or event.age_group.category
    for item in items:
        value = item.result_value
        if illegal_wind and rules.wind_not_for_records(item.wind):
            # лучшая попытка с попутным больше +2,0: разряд по лучшей попытке с допустимым ветром
            legal = [m for m, w in _valid_marks(item) if not rules.wind_not_for_records(w)] if d.group == "jump_h" else []
            value = max(legal) if legal else None
        if item.status or not is_belarusian(item.athlete) or value is None:
            item.rank = ""
        else:
            item.rank = ranks.rank_for(key, event.sex, category, value, event.competition.start_date)


def is_out_of_competition(item) -> bool:
    """Вне конкурса (в/к): выступает, но места не получает и в протоколе идёт после всех с местами."""
    row = item.entry_row
    return row.scoring_part() == row.Participation.OUT_OF_COMPETITION


def _rank_group(group: str, items: list[HeatEntry]) -> None:
    vk = {i.pk for i in items if is_out_of_competition(i)}
    if vk:
        for item in items:
            if item.pk in vk:
                item.place = None
        items = [i for i in items if i.pk not in vk]
    active = [i for i in items if not i.status]
    if group in FIELD_GROUPS:
        ranked = rules.rank_horizontal([(i.pk, [m for m, _ in _valid_marks(i)]) for i in active])
    elif group == "jump_v":
        ranked = rules.rank_vertical([(i.pk, _vertical_record(i)) for i in active],
                                     {i.pk: rules.parse_jump_off(i.jump_off) for i in active if i.jump_off})
    elif group == "combined":
        from . import combined_parts

        places = combined_parts.rank(items)
        for item in items:
            item.place = places.get(item.pk)
        return
    else:
        ranked = rules.rank_track([(i.pk, i.result_value) for i in active])
    places = {r.key: r.place for r in ranked}
    for item in items:
        item.place = places.get(item.pk)


@transaction.atomic
def recompute_event(event) -> None:
    """Результат и места всех записей вида: в беге места по забегу, в технике по всему кругу; каждый круг отдельно."""
    group = event.discipline.group
    heats = list(event.heats.prefetch_related("entries__entry_row"))
    from apps.athletes.services import records as national_records

    from . import meet_records

    national = national_records.record_for_event(event)
    meet = meet_records.record_for_event(event)
    if group == "combined":
        from . import combined_parts

        # виды многоборья: сумма, статус (снялся) и места после каждого вида
        combined_parts.apply(event, [i for h in heats for i in h.entries.all()])
    for heat in heats:
        for item in heat.entries.all():
            fill_entry(group, item, event.discipline.distance_m, event.competition.is_indoor)
            item.record = item.record_manual or _beats_record(event, item, national)
            item.meet_record = meet_records.beats(event, item, meet)
    rounds: dict[int, list] = {}
    for heat in heats:
        rounds.setdefault(heat.round, []).append(heat)
    for same_round in rounds.values():                       # места считаются отдельно в каждом круге
        # Один круг из нескольких забегов без следующих кругов (финал по времени): места общие по всем забегам.
        # В забегах перед полуфиналом или финалом место нужно внутри забега: по нему идёт выход (Q)
        timed_final = not event.multi_round and not any(h.name for h in same_round)
        if group in FIELD_GROUPS or group == "jump_v" or len(same_round) == 1 or timed_final:
            _rank_group(group, [i for h in same_round for i in h.entries.all()])
        else:
            for heat in same_round:
                _rank_group(group, list(heat.entries.all()))
    for same_round in rounds.values():
        # Финал А и Финал Б: Финал Б занимает места после Финала А, даже если результат в нём лучше
        if len(same_round) > 1 and all(h.name for h in same_round):
            offset = 0
            for heat in sorted(same_round, key=lambda h: h.number):
                entries = list(heat.entries.all())
                for item in entries:
                    if item.place is not None:
                        item.place += offset
                offset += len(entries)
    for heat in heats:
        _assign_ranks(event, list(heat.entries.all()))
        for item in heat.entries.all():
            item.save(update_fields=["status", "status_note", "result_value", "result", "wind", "reaction",
                                     "attempts", "jump_off", "place", "rank", "note", "record", "meet_record",
                                     "void_reason", "manual"])
    meet_records.sync_event(event, [i for h in heats for i in h.entries.all()])
    if event.results_official_at and not event.review_at:
        # правка уже утверждённого вида: карточки спортсменов, ЛР и СБ тоже (на пересмотре — после утверждения)
        from apps.athletes.services import portal_results

        portal_results.sync_event_safely(event)
        from apps.protocols.services import published as _published
        _published.schedule(event.competition_id)          # итоговый PDF собирается в фоне
    # Результаты изменились (ввод секретаря, оператора, приём из Lynx): готовые страницы онлайна устарели,
    # зрители получают сигнал обновиться
    from apps.lynx.services import push

    push.notify(event.competition_id, {"t": "tables"}, event_id=event.pk)


def top_eight(event, heats) -> dict | None:
    """Блок «после трёх попыток» для ввода результатов длины, тройного и метаний: кто продолжает и порядок
    попыток 4-6. Только финал (в квалификации три попытки) и только когда три попытки внесены у всех."""
    if event.discipline.group not in FIELD_GROUPS:
        return None
    final = [h for h in heats if not event.multi_round or h.round == 3]
    items = [i for h in final for i in sorted(h.entries.all(), key=lambda i: (h.number, i.position)) if not i.status]
    if not items:
        return None

    def first_three(item):
        cells = [(a.get("m") or "").strip() for a in (item.attempts or [])[:3]]
        return [parse_mark(c) for c in cells if c]              # незаполненная попытка не считается сделанной

    order = rules.final_eight([(i.pk, first_three(i)) for i in items])
    if order is None:
        return {"ready": False}
    by_pk = {i.pk: i for i in items}
    return {"ready": True, "order": [by_pk[pk] for pk in order],
            "out": [i for i in items if i.pk not in set(order)], "all": len(order) == len(items)}


def fingerprint(item: HeatEntry) -> str:
    """Отпечаток введённых данных записи: по нему видно, что запись изменилась, пока страница ввода была открыта."""
    import hashlib
    import json

    raw = json.dumps([str(item.result_value), item.status, item.attempts, str(item.reaction), item.void_reason,
                      item.jump_off],
                     ensure_ascii=False, sort_keys=True)
    return hashlib.sha1(raw.encode()).hexdigest()[:12]


def _posted_ids(post) -> set[str]:
    """Записи, поля которых есть в отправленной форме. Остальные записи вида (другой круг, новая строка) не трогаем."""
    ids = set()
    for name in post:
        prefix, _, rest = name.partition("-")
        if prefix in ("status", "time", "react", "void", "snote", "note", "rec", "m", "w", "h", "seen", "card", "crule"):
            ids.add(rest.split("-")[0])
    return ids


def read_post(event, post, conflicts: list | None = None, keep_thousandths: bool = False) -> list[str]:
    """Записывает введённое в записи вида (без сохранения мест) и возвращает список высот для вертикальных.
    Пишутся только записи, которые были в форме. Запись, изменённую кем-то после открытия страницы (принята из Lynx,
    правка во второй вкладке), не перезаписываем: она попадает в conflicts."""
    group = event.discipline.group
    heights = clean_heights(post.get("heights", "")) if group == "jump_v" else []
    posted = _posted_ids(post)
    for item in HeatEntry.objects.filter(heat__event=event):
        key = str(item.pk)
        if key not in posted:
            continue
        seen = post.get(f"seen-{key}")
        if seen and seen != fingerprint(item):
            if conflicts is not None:
                conflicts.append(item)
            continue
        item.status = post.get(f"status-{key}", "")
        if item.status not in {c for c, _ in HeatEntry.Status.choices}:
            item.status = ""
        if f"snote-{key}" in post or not item.status:
            item.status_note = post.get(f"snote-{key}", "").strip()[:60]
        if f"note-{key}" in post:
            item.note = post.get(f"note-{key}", "").strip()[:120]
        if f"card-{key}" in post:
            item.card = post.get(f"card-{key}", "")
            if item.card not in {c for c, _ in HeatEntry.Card.choices}:
                item.card = ""
            item.card_rule = post.get(f"crule-{key}", "").strip()[:20] if item.card else ""
        if group == "jump_v":
            cells = {}
            # только высоты из поля: ошибочную высоту секретарь стирает — её клетки и колонка убираются
            for h in heights:
                cell = normalize_cell(post.get(f"h-{key}-{h}", (item.attempts or {}).get(h, "")))
                if cell:
                    cells[h] = cell
            item.attempts = cells
            if f"jo-{key}" in post:
                item.jump_off = rules.format_jump_off(rules.parse_jump_off(post.get(f"jo-{key}", "")))[:120]
        elif group in FIELD_GROUPS:
            item.attempts = [{"m": format_mark(post.get(f"m-{key}-{n}", "")), "w": post.get(f"w-{key}-{n}", "").strip()}
                             for n in range(1, 7)]
        else:
            text = normalize_time_text(post.get(f"time-{key}", ""))
            shown = (item.result or "").replace("*", "") if item.result_value is not None else ""
            if not (shown and text.strip() == shown):
                # время не трогали: тысячные из Lynx остаются (в поле показано округлённое до сотых)
                item.result_value = parse_time(text)
                # ввод с телефона (keep_thousandths): набрали три знака после точки (7.231) — так и показываем.
                # Экран секретаря округляет вверх до сотых по правилам WA
                decimals = text.strip().rsplit(".", 1)[1] if "." in text else ""
                item.thousandths = keep_thousandths and item.result_value is not None and len(decimals) >= 3
            item.reaction = _reaction(post.get(f"react-{key}", ""))
            item.wind = None if event.competition.is_indoor else parse_wind(post.get(f"wind-h{item.heat_id}", ""))
            item.manual = bool(post.get(f"hand-h{item.heat_id}"))
        if f"rec-{key}" in post:
            item.record = item.record_manual = True
        item.void_reason = post.get(f"void-{key}", "").strip()[:120]
        item.save(update_fields=["status", "status_note", "card", "card_rule", "note", "attempts", "jump_off", "result_value", "reaction",
                                 "wind", "record", "record_manual", "void_reason", "manual", "thousandths", "updated_at"])
    return heights


def _reaction(text: str) -> Decimal | None:
    text = (text or "").strip().replace(",", ".")
    try:
        return Decimal(text).quantize(Decimal("0.001")) if text else None
    except InvalidOperation:
        return None
