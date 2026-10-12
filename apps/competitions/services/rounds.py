"""Круги вида в расписании: «60 м · забеги», «60 м · финал», «400 м · финал А».

Если вид идёт в несколько кругов, в расписании подписывается каждый круг. Время круга берётся из сформированных
забегов; пока их нет, из правил выхода (у правила можно задать время начала); первый круг идёт со временем вида."""

from __future__ import annotations

from datetime import datetime, time

from django.utils import timezone

TECH = ("jump_h", "jump_v", "throw")
DEST_LABEL = {"semi": "полуфинал", "final": "финал", "finalA": "финал А", "finalB": "финал Б"}
ROUND_LABEL = {1: "забеги", 2: "полуфинал", 3: "финал"}


def parse_start(event, value: str, day: str = ""):
    """«14:30» → время на выбранный день, а без дня на дату начала вида."""
    if not value or event.start_at is None:
        return None
    try:
        hour, minute = (int(x) for x in value.split(":")[:2])
    except ValueError:
        return None
    try:
        date_ = datetime.strptime(day, "%Y-%m-%d").date() if day else timezone.localtime(event.start_at).date()
    except ValueError:
        date_ = timezone.localtime(event.start_at).date()
    return timezone.make_aware(datetime.combine(date_, time(hour, minute)))


def plan(event) -> list[dict]:
    """Запланированные в программе круги вида: [{"dest": "final", "day": "2027-02-21", "time": "16:05"}], по порядку кругов."""
    from apps.protocols.services import advance

    out = [e for e in (event.round_plan or []) if e.get("dest") in advance.DEST]
    return sorted(out, key=lambda e: (advance.DEST_ROUND[e["dest"]], e["dest"]))


def rows(event) -> list[dict]:
    """[{"start": datetime, "label": "финал", "key": ...}] по времени. У вида с одним кругом одна строка без подписи."""
    from apps.protocols.services import advance

    heats = list(event.heats.all())
    if not event.multi_round:
        starts = [h.start_at for h in heats if h.start_at]
        start = event.start_at or (min(starts) if starts else None)
        return [{"start": start, "label": "", "key": "single"}] if start else []
    tech = event.discipline.group in TECH
    items: dict[tuple, dict] = {}
    first_round = min((h.round for h in heats), default=1)
    for heat in sorted(heats, key=lambda h: (h.round, h.number)):
        key = (heat.round, heat.name)
        if heat.round == first_round and not heat.name:
            label = "квалификация" if tech and heat.round == 1 else ROUND_LABEL.get(heat.round, "")
            label = label if not (tech and heat.round == 3) else "финал"
        else:
            label = heat.name.lower().replace("финал а", "финал А").replace("финал б", "финал Б") if heat.name \
                else ROUND_LABEL.get(heat.round, "")
        item = items.setdefault(key, {"start": None, "label": label, "key": key})
        if heat.start_at and (item["start"] is None or heat.start_at < item["start"]):
            item["start"] = heat.start_at
    if not items and event.start_at:
        items[(1, "")] = {"start": event.start_at, "label": "квалификация" if tech else "забеги", "key": (1, "")}
    elif items:
        first = items.get((first_round, ""))
        if first is not None and first["start"] is None:
            first["start"] = event.start_at
    for entry in plan(event):
        round_number = advance.DEST_ROUND[entry["dest"]]
        key = (round_number, advance.DEST_NAME.get(entry["dest"], ""))
        if key in items:
            continue
        items[key] = {"start": parse_start(event, entry.get("time", ""), entry.get("day", "")),
                      "label": DEST_LABEL[entry["dest"]], "key": key}
    for tier in advance.rules(event):                  # круг, заданный только правилом, без строки в программе
        round_number = advance.DEST_ROUND[tier["dest"]]
        key = (round_number, advance.DEST_NAME.get(tier["dest"], ""))
        if key in items:
            continue
        items[key] = {"start": parse_start(event, tier.get("start", ""), tier.get("day", "")),
                      "label": DEST_LABEL[tier["dest"]], "key": key}
    result = [i for i in items.values() if i["start"] is not None]
    return sorted(result, key=lambda i: i["start"])
