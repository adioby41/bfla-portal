"""Тенденции финалов чемпионатов мира и Европы: как меняются результаты 1-го, 3-го и 8-го места и чего ждать
на следующем чемпионате. Данные — apps/analytics/data/championships.csv (взрослые, с 2009 года).

Тенденция — наклон Тейла–Сена (медиана наклонов по всем парам чемпионатов): одна неудачная или ветреная
финальная гонка его почти не сдвигает. Ожидаемый результат — уровень последних трёх чемпионатов плюс тенденция
до нужного года."""

from __future__ import annotations

import csv
import statistics
from functools import lru_cache
from pathlib import Path

DATA = Path(__file__).parent / "data" / "championships.csv"
PLACES = ("first", "third", "eighth")
CHAMPS = {"WCH": "ЧМ", "ECH": "ЧЕ"}
NEXT = {"WCH": 2, "ECH": 2}       # чемпионаты раз в два года (ЧМ 2027, ЧЕ 2028)


@lru_cache(maxsize=1)
def rows() -> list[dict]:
    with DATA.open(encoding="utf-8") as fh:
        lines = [line for line in fh if not line.startswith("#")]
    return list(csv.DictReader(lines, delimiter=";"))


def theil_sen(points: list[tuple[int, float]]) -> float | None:
    """Медиана наклонов по всем парам точек (единиц результата в год)."""
    slopes = [(b[1] - a[1]) / (b[0] - a[0]) for i, a in enumerate(points) for b in points[i + 1:] if b[0] != a[0]]
    return statistics.median(slopes) if slopes else None


def project(points: list[tuple[int, float]], year: int, recent: int = 3) -> dict | None:
    """Ожидаемый результат в year: медиана последних recent чемпионатов, сдвинутая по тенденции."""
    points = sorted(points)
    if not points:
        return None
    last = points[-recent:]
    level = statistics.median(v for _, v in last)
    at = statistics.median(y for y, _ in last)
    slope = theil_sen(points) if len(points) >= 3 else None
    value = level + (slope or 0) * (year - at)
    return {"value": value, "level": level, "slope": slope, "n": len(points), "last_year": points[-1][0]}


def trends(target_year: int | None = None) -> dict:
    """{(чемпионат, код вида, пол): {...}} — по каждому месту история, тенденция за 10 лет в процентах
    (плюс — результаты растут) и ожидаемый результат на ближайший чемпионат не раньше target_year."""
    from apps.competitions.models import Discipline
    from apps.entries.services.validation import parse_result

    units = dict(Discipline.objects.values_list("code", "unit"))
    series: dict[tuple, dict] = {}
    for r in rows():
        unit = units.get(r["code"])
        if not unit:
            continue
        key = (r["champ"], r["code"], r["sex"])
        s = series.setdefault(key, {p: [] for p in PLACES} | {"history": []})
        s["history"].append({"year": int(r["year"]), **{p: r[p] for p in PLACES}})
        for p in PLACES:
            if r[p]:
                try:
                    s[p].append((int(r["year"]), float(parse_result(r[p], unit))))
                except ValueError:
                    pass
    out = {}
    for (champ, code, sex), s in series.items():
        lower = units[code] == "time"
        last = max(h["year"] for h in s["history"])
        year = last + NEXT[champ]
        while target_year and year < target_year:
            year += NEXT[champ]
        item = {"champ": champ, "code": code, "sex": sex, "year": year, "lower": lower, "unit": units[code],
                "history": sorted(s["history"], key=lambda h: h["year"])}
        for p in PLACES:
            pr = project(s[p], year)
            if pr and pr["slope"] is not None and pr["level"]:
                per10 = pr["slope"] * 10 / pr["level"] * 100
                pr["per10"] = round(-per10 if lower else per10, 1)       # плюс — результаты стали сильнее
            item[p] = pr
        out[(champ, code, sex)] = item
    return out
