"""Расписание call room (комнаты регистрации участников).

По образцу расписания Чемпионата РБ: у каждого вида четыре времени: начало регистрации, окончание регистрации
(на 10 минут позже), выход из call room (ещё на 3 минуты позже) и начало соревнований.
Начало регистрации считается от начала вида: бег 26 минут, барьеры 29, прыжки в длину и тройной 40, высота 45,
шест 56, метания 35. Секретарь правит минуты у каждого вида и публикует расписание."""

from __future__ import annotations

from datetime import timedelta

from django.utils import timezone

CLOSE_AFTER = 10
EXIT_AFTER = 13
DEFAULT_OPEN = {"high-jump": 45, "pole-vault": 56}
GROUP_OPEN = {"jump_h": 40, "jump_v": 45, "throw": 35, "hurdles": 29}
TRACK_OPEN = 26
ROUND_WORD = {1: "забеги", 2: "полуфинал", 3: "финал"}
SEX = {"M": "М", "F": "Ж", "X": "Микс"}
SEX_ORDER = {"M": 0, "F": 1, "X": 2}


def default_open(event) -> int:
    d = event.discipline
    return DEFAULT_OPEN.get(d.code) or GROUP_OPEN.get(d.group) or TRACK_OPEN


def open_minutes(event) -> int:
    return event.callroom_open_min if event.callroom_open_min is not None else default_open(event)


def _name(event, round_number: int | None) -> str:
    name = event.discipline.name
    if round_number is not None:
        name += f" ({ROUND_WORD.get(round_number, 'круг')})"
    return name


def rows(competition, events) -> list[dict]:
    """Строки расписания: по кругам вида, если кругов несколько; вид без времени пропускается."""
    out = []
    for event in events:
        heats = list(event.heats.all())
        by_round: dict[int, list] = {}
        for h in heats:
            if h.start_at:
                by_round.setdefault(h.round, []).append(h.start_at)
        items = [(r, min(times)) for r, times in sorted(by_round.items())] if by_round else (
            [(None, event.start_at)] if event.start_at else [])
        multi = len(items) > 1 or (event.multi_round and items and items[0][0] is not None)
        for round_number, start in items:
            opens = start - timedelta(minutes=open_minutes(event))
            out.append({
                "event": event, "minutes": open_minutes(event), "sex": event.sex,
                "sex_label": SEX.get(event.sex, ""), "name": _name(event, round_number if multi else None),
                "start": timezone.localtime(start), "open": timezone.localtime(opens),
                "close": timezone.localtime(opens + timedelta(minutes=CLOSE_AFTER)),
                "exit": timezone.localtime(opens + timedelta(minutes=EXIT_AFTER)),
            })
    return out


def by_day(competition, events) -> dict:
    """День → {"men", "women", "mixed", "all"}: по полу и общий список по времени начала регистрации."""
    days: dict = {}
    for row in rows(competition, events):
        days.setdefault(row["start"].date(), []).append(row)
    result = {}
    for day, items in sorted(days.items()):
        items.sort(key=lambda r: (r["open"], r["start"], SEX_ORDER.get(r["sex"], 3)))
        result[day] = {"men": [r for r in items if r["sex"] == "M"], "women": [r for r in items if r["sex"] == "F"],
                       "mixed": [r for r in items if r["sex"] == "X"], "all": items}
        t = result[day]
        t["sections"] = [("Мужчины", t["men"]), ("Женщины", t["women"]), ("Смешанные", t["mixed"])]
    return result
