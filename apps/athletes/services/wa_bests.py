"""PB и SB из профилей World Athletics (собирает tools/fetch_national_team.py) → ЛР и СБ спортсменов базы.

Берётся лучший результат вида, повторы «=» и результаты с другим весом снаряда пропускаются.
Лучше записанного в базе: заменяет, хуже или равно: остаётся прежнее."""

import re
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from apps.competitions.models import Discipline
from apps.entries.services.validation import parse_result

from ..models import Athlete, PersonalBest, SeasonBest

MONTHS = {m: i for i, m in enumerate(
    ["JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC"], 1)}
FIELD = {"High Jump": "high-jump", "Pole Vault": "pole-vault", "Long Jump": "long-jump", "Triple Jump": "triple-jump",
         "Shot Put": "shot-put", "Discus Throw": "discus", "Hammer Throw": "hammer", "Javelin Throw": "javelin",
         "Heptathlon": "combined-7", "Decathlon": "combined-10", "Pentathlon Short Track": "combined-5"}


def discipline_code(name: str) -> str | None:
    """«100 Metres» → run-100, «200 Metres Short Track» → run-200-sh, «60 Metres Hurdles» → hurdles-60."""
    if name in FIELD:
        return FIELD[name]
    m = re.fullmatch(r"(\d+) Metres( Hurdles| Steeplechase)?( Short Track)?", name)
    if not m:
        return None  # эстафеты, снаряды другого веса (в скобках) и прочее
    distance, kind, short = m.group(1), m.group(2), m.group(3)
    prefix = "hurdles" if kind == " Hurdles" else "steeple" if kind == " Steeplechase" else "run"
    return f"{prefix}-{distance}" + ("-sh" if short else "")


def parse_date(text: str) -> date | None:
    m = re.fullmatch(r"(\d{1,2}) ([A-Z]{3}) (\d{4})", text.strip().upper())
    return date(int(m.group(3)), MONTHS[m.group(2)], int(m.group(1))) if m and m.group(2) in MONTHS else None


def clean_mark(mark: str) -> str:
    return re.sub(r"[^0-9.:,]", "", mark)


def norm(text: str) -> str:
    return text.strip().casefold().replace("ё", "е")


def find_athlete(name: str, birth: str) -> Athlete | None:
    """«Недосеков Максим» + «21.01.1998» → спортсмен базы."""
    parts = name.split()
    try:
        day, month, year = (int(x) for x in birth.split("."))
        born = date(year, month, day)
    except ValueError:
        return None
    if len(parts) < 2:
        return None
    last, first = norm(parts[0]), norm(parts[1])
    for athlete in Athlete.objects.filter(birth_date=born):
        if norm(athlete.last_name) == last and norm(athlete.first_name) == first:
            return athlete
    return None


@dataclass
class Item:
    athlete: Athlete
    discipline: Discipline
    kind: str            # PB или SB
    result: str
    value: Decimal
    wind: Decimal | None
    on: date
    venue: str
    source: str
    action: str = ""     # add, replace, keep
    old: str = ""


def _best(results: list[dict], discipline: Discipline):
    best = None
    for r in results:
        mark, on = clean_mark(r["mark"]), parse_date(r["date"])
        if not mark or on is None or r.get("not_legal"):
            continue
        try:
            value = parse_result(mark, discipline.unit)
        except ValueError:
            continue
        better = best is None or (value < best[0] if discipline.unit == "time" else value > best[0])
        if better:
            best = (value, mark, r, on)
    return best


def _lookup(item: Item) -> dict:
    lookup = {"athlete": item.athlete, "discipline": item.discipline}
    if item.kind == "SB":
        lookup["season"] = item.on.year
    return lookup


def plan(rows: list[dict]) -> tuple[list[Item], list[str]]:
    """Что записать и замечания (нет в базе, нет вида, нет данных)."""
    items, notes = [], []
    disciplines = {d.code: d for d in Discipline.objects.all()}
    for row in rows:
        if not row.get("pb") and not row.get("sb"):
            notes.append(f"{row['name']}: на WA нет PB и SB" if row.get("wa_url") else f"{row['name']}: нет ссылки на WA")
            continue
        athlete = find_athlete(row["name"], row["birth_date"])
        if athlete is None:
            notes.append(f"{row['name']} {row['birth_date']}: нет в базе портала")
            continue
        for kind, key in (("PB", "pb"), ("SB", "sb")):
            by_discipline: dict[str, list[dict]] = {}
            for r in row.get(key, []):
                code = discipline_code(r["discipline"])
                if code in disciplines:
                    by_discipline.setdefault(code, []).append(r)
            for code, results in by_discipline.items():
                best = _best(results, disciplines[code])
                if best is None:
                    continue
                value, mark, r, on = best
                wind = Decimal(r["wind"]).quantize(Decimal("0.1")) if r.get("wind") else None
                items.append(Item(athlete, disciplines[code], kind, mark, value, wind, on,
                                  (r.get("competition") or r.get("venue") or "")[:200], row.get("wa_url", "")))
    for item in items:
        model = PersonalBest if item.kind == "PB" else SeasonBest
        existing = model.objects.filter(**_lookup(item)).first()
        if existing is None:
            item.action = "add"
            continue
        item.old = existing.result
        old_value = existing.value
        if old_value is None:
            try:
                old_value = parse_result(existing.result, item.discipline.unit)
            except ValueError:
                old_value = None
        better = old_value is None or (item.value < old_value if item.discipline.unit == "time"
                                       else item.value > old_value)
        item.action = "replace" if better else "keep"
    return items, notes


def apply(items: list[Item]) -> int:
    written = 0
    for item in items:
        if item.action == "keep":
            continue
        model = PersonalBest if item.kind == "PB" else SeasonBest
        model.objects.update_or_create(**_lookup(item), defaults={
            "result": item.result, "value": item.value, "wind": item.wind, "date": item.on,
            "competition": item.venue, "source": item.source})
        written += 1
    return written
