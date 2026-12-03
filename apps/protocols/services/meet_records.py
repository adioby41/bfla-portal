"""Рекорды турнира (турнир памяти Карбышева): какой рекорд действует для вида, побит ли он, обновление таблицы.

Рекорд на соревновании сравнивается с рекордами, которые были до него: строки из таблицы организаторов и рекорды,
поставленные на портале на более ранних соревнованиях турнира. Поэтому исправление результата снимает отметку и
возвращает прежний рекорд, а два рекорда подряд в одном виде (забег и финал) отмечаются оба.

Сравнение строгое: равный результат рекорд не обновляет. Ветер больше +2,0 в рекорд не идёт. По регламенту турнира
к ручному времени в беге добавляется 0,40 с (поле турнира «добавка к ручному времени»)."""

from __future__ import annotations

import re
from decimal import Decimal

from django.db.models import Q

from apps.protocols.models import MeetRecord

from . import results as rules

LABEL = "MR"
TITLE = "Рекорд турнира"
GROUP_TITLES = {"": "Эстафета", "U18": "Старшая группа", "U16": "Младшая группа"}


def _base(code: str) -> str:
    return code.removesuffix("-sh")


def is_hand_time(discipline, result: str) -> bool:
    """Время с десятыми (5:37.8, 7.0): ручной хронометраж."""
    return discipline.unit == "time" and bool(re.fullmatch(r"(?:\d+:)*\d{1,2}[.,]\d", (result or "").strip()))


def comparable(record: MeetRecord, addition: Decimal) -> Decimal | None:
    """Значение рекорда для сравнения: ручное время с добавкой по регламенту."""
    if record.value is None:
        return None
    if addition and is_hand_time(record.discipline, record.result):
        return record.value + addition
    return record.value


def _better(lower: bool, a: Decimal, b: Decimal) -> bool:
    return a < b if lower else a > b


def candidates(competition, sex: str, category: str, discipline):
    """Строки таблицы для вида: та же группа (или общая), тот же вид (манеж и стадион одно), до этого соревнования."""
    record_set = competition.meet_records
    if record_set is None:
        return []
    rows = (MeetRecord.objects.filter(record_set=record_set, sex=sex)
            .filter(Q(age_category=category) | Q(age_category=""))
            .filter(Q(competition__isnull=True) | Q(competition__start_date__lt=competition.start_date))
            .select_related("discipline"))
    return [r for r in rows if _base(r.discipline.code) == _base(discipline.code)]


def record_for_event(event) -> MeetRecord | None:
    """Действующий рекорд турнира для вида соревнования (до его начала); None, если у соревнования нет таблицы."""
    competition = event.competition
    if competition.meet_records_id is None:
        return None
    addition = competition.meet_records.hand_timing_addition
    rows = [r for r in candidates(competition, event.sex, event.age_group.category, event.discipline)
            if comparable(r, addition) is not None]
    if not rows:
        return None
    lower = event.discipline.lower_is_better
    return min(rows, key=lambda r: comparable(r, addition) if lower else -comparable(r, addition))


def result_value(event, item) -> Decimal | None:
    """Результат участника для сравнения с рекордом; None, если в рекорд не идёт."""
    if item.status or item.result_value is None:
        return None
    d = event.discipline
    if rules.wind_affects(d.group, d.distance_m) and not event.competition.is_indoor \
            and rules.wind_not_for_records(item.wind):
        return None
    value = item.result_value
    if d.lower_is_better:
        # в протоколе время округляется вверх (до сотых, ручное до десятых)
        value = rules.round_time_up(value, rules.time_step(d.group, d.distance_m, item.manual))
        if item.manual and event.competition.meet_records_id:
            value += event.competition.meet_records.hand_timing_addition
    return value


def beats(event, item, record: MeetRecord | None) -> bool:
    if record is None:
        return False
    value = result_value(event, item)
    if value is None:
        return False
    old = comparable(record, event.competition.meet_records.hand_timing_addition)
    return old is not None and _better(event.discipline.lower_is_better, value, old)


def sync_event(event, items) -> None:
    """Таблица рекордов после пересчёта вида: рекорд этого вида на этом соревновании — лучший отмеченный результат."""
    competition = event.competition
    MeetRecord.objects.filter(competition=competition, heat_entry__heat__event=event).delete()
    if competition.meet_records_id is None:
        return
    marked = [i for i in items if i.meet_record]
    if not marked:
        return
    lower = event.discipline.lower_is_better
    best = min(marked, key=lambda i: result_value(event, i) if lower else -result_value(event, i))
    MeetRecord.objects.create(
        record_set=competition.meet_records, sex=event.sex,
        age_category="" if event.discipline.is_relay else event.age_group.category,
        discipline=event.discipline, result=(best.result or "").replace("*", "").strip(), value=best.result_value,
        athlete_name=_holder(best, competition), city=_city(best, competition), year=competition.start_date.year,
        competition=competition, heat_entry=best)


def _holder(item, competition) -> str:
    """Эстафета: команда, иначе фамилия и имя."""
    return _city(item, competition) if item.is_relay else item.athlete.full_name


def _city(item, competition) -> str:
    try:
        return item.entry_row.affiliation(competition)
    except Exception:          # принадлежность не обязательна для таблицы рекордов
        return ""


def table(record_set) -> list[dict]:
    """Действующие рекорды турнира для страницы: по полу и группе, в каждом виде лучшая строка.
    Новые рекорды (поставленные на портале) с флагом new."""
    if record_set is None:
        return []
    addition = record_set.hand_timing_addition
    best: dict[tuple, MeetRecord] = {}
    rows = MeetRecord.objects.filter(record_set=record_set).select_related("discipline", "competition", "heat_entry__athlete")
    for r in rows:
        value = comparable(r, addition)
        if value is None:
            continue
        key = (r.sex, r.age_category, _base(r.discipline.code))
        cur = best.get(key)
        if cur is None or _better(r.discipline.lower_is_better, value, comparable(cur, addition)):
            best[key] = r
    out = []
    for sex, sex_title in (("M", "Юноши"), ("F", "Девушки")):
        groups = []
        present = {c for (s, c, _) in best if s == sex}
        order = ["", "U18", "U16"] + sorted(present - {"", "U18", "U16"})
        for category in [c for c in order if c in present]:
            items = sorted((r for (s, c, _), r in best.items() if s == sex and c == category),
                           key=lambda r: r.discipline.sort_order)
            if items:
                groups.append({"title": GROUP_TITLES.get(category, category), "rows": items})
        if groups:
            out.append({"title": sex_title, "groups": groups})
    return out


def box_row(record: MeetRecord | None) -> dict | None:
    """Строка рамки рекордов в протоколе."""
    if record is None:
        return None
    holder = record.athlete_name + (f" ({record.city})" if record.city and record.city != record.athlete_name else "")
    return {"label": TITLE, "result": record.result, "holder": holder, "date": str(record.year)}
