"""Профиль World Athletics (публичная страница) → карточка: ссылка, достижения, результаты (СБ по сезонам, старты
последнего сезона, ЛР) и отчёт сверки с нашей базой.

Данные — словарь из tools/fetch_wa_profile.py: basic, honours, pb, progression, years ({год: resultsByEvent}).
Результат WA, который уже есть у нас (тот же вид, дата ±1 день, то же значение), второй раз не пишется;
если в тот же день у нас другое значение — это расхождение для отчёта."""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from decimal import Decimal

from django.db import transaction

from apps.competitions.models import Discipline
from apps.entries.services.validation import parse_result

from ..models import Achievement, Athlete, ProtocolResult, SeasonBest
from .protocol_results import rebuild_bests

SOURCE = "WA"
CATEGORIES = {
    "Olympic Games": "Олимпийские игры", "World Championships": "Чемпионат мира",
    "World Indoor Championships": "Чемпионат мира в помещении", "World (Continental) Cup": "Континентальный кубок",
    "World U20 Championships": "Чемпионат мира U20", "World U18 Championships": "Чемпионат мира U18",
    "World Athletics Relays": "Эстафеты World Athletics", "World Race Walking Team Championships": "Командный чемпионат мира по ходьбе",
    "European Championships": "Чемпионат Европы", "European Indoor Championships": "Чемпионат Европы в помещении",
    "European U23 Championships": "Чемпионат Европы U23", "European U20 Championships": "Чемпионат Европы U20",
    "European U18 Championships": "Чемпионат Европы U18", "European Team Championships": "Командный чемпионат Европы",
    "European Games": "Европейские игры", "World University Games": "Универсиада", "Universiade": "Универсиада",
    "Youth Olympic Games": "Юношеские Олимпийские игры", "National Championships": "Чемпионат Беларуси",
    "National Indoor Championships": "Чемпионат Беларуси в помещении",
}
RUN = {"50": 50, "150": 150, "60": 60, "100": 100, "110": 110, "200": 200, "300": 300, "400": 400, "600": 600, "800": 800, "1000": 1000, "1500": 1500,
       "2000": 2000, "3000": 3000, "5000": 5000, "10,000": 10000}
FIELD = {"High Jump": "high-jump", "Pole Vault": "pole-vault", "Long Jump": "long-jump", "Triple Jump": "triple-jump",
         "Shot Put": "shot-put", "Discus Throw": "discus", "Hammer Throw": "hammer", "Javelin Throw": "javelin",
         "Decathlon": "combined-10", "Heptathlon": "combined-7", "Pentathlon": "combined-5", "Octathlon": "combined-8"}
# эстафеты, шоссе, миля; многоборья юношей/юниоров — те же виды со своей пометкой
OTHER = {
    "4x100 Metres Relay": "relay-4x100", "4x400 Metres Relay": "relay-4x400", "4x800 Metres Relay": "relay-4x800",
    "4x200 Metres Relay Short Track": "relay-4x200-sh", "4x400 Metres Relay Short Track": "relay-4x400-sh",
    "4x100 Metres Relay Mixed": "relay-mixed-4x100", "4x400 Metres Relay Mixed": "relay-mixed-4x400",
    "4x400 Metres Relay Mixed Short Track": "relay-mixed-4x400-sh",
    "Half Marathon": "half-marathon", "Marathon": "marathon", "Half Marathon Race Walk": "walk-half-marathon",
    "Mile": "run-mile", "Mile Short Track": "run-mile-sh", "20,000 Metres Race Walk": "walk-20000",
    "15 Kilometers Race Walk": "walk-15km", "15 Kilometres Race Walk": "walk-15km",
    "5 Kilometres Road": "road-5km", "10 Kilometres Road": "road-10km", "15 Kilometres Road": "road-15km",
    "20 Kilometres Road": "road-20km", "25 Kilometres Road": "road-25km",
}
AGE_COMBINED = re.compile(r"^(Decathlon|Heptathlon|Octathlon|Pentathlon) (U20|U18|Boys|Girls)( Short Track)?$")
ROUNDS = {"F": "финал", "SF": "полуфинал", "H": "забеги", "Q": "квалификация", "QF": "забеги"}
FIELD_GROUPS = ("jump_h", "jump_v", "throw")      # в технических видах нет забегов: квалификация и финал
THROW_RU = {"shot-put": "ядро", "discus": "диск", "javelin": "копьё", "hammer": "молот"}


def wa_date(text: str) -> date | None:
    try:
        return datetime.strptime(text.strip().title(), "%d %b %Y").date()
    except (ValueError, AttributeError):
        return None


def discipline_code(name: str, indoor: bool) -> tuple[str | None, str]:
    """Код нашей дисциплины и пометка снаряда/барьеров из названия WA: «Shot Put (5kg)», «110 Metres Hurdles (99.0cm)»."""
    note = ""
    if name in OTHER:
        return OTHER[name], ""
    age = AGE_COMBINED.match(name)
    if age:
        code, _ = discipline_code(age.group(1) + (age.group(3) or ""), indoor)
        return code, {"Boys": "U18", "Girls": "U18"}.get(age.group(2), age.group(2))
    name = re.sub(r"^(\d+)m hurdles", r"\1 Metres Hurdles", name)
    old = "(old)" in name                       # копьё старого образца (женщины до 1999, мужчины до 1986): без очков WA
    m = re.search(r"\(([\d.,]+)\s*(kg|g|cm)\)", name)
    base = re.sub(r"\s*\(.*?\)", "", name).replace(" Short Track", "").strip()
    short = "Short Track" in name or indoor
    code = FIELD.get(base)
    if code is None:
        r = re.match(r"([\d,]+) Metres( Hurdles| Steeplechase| Race Walk)?$", base)
        w = re.match(r"(\d+) Kilometres Race Walk$", base)
        if r and r.group(1) in RUN:
            meters = RUN[r.group(1)]
            kind = (r.group(2) or "").strip()
            if kind == "Hurdles":
                code = f"hurdles-{meters}"
            elif kind == "Steeplechase":
                code = f"steeple-{meters}"
            elif kind == "Race Walk":
                # метры — стадион (в манеже «-sh»), километры — шоссе
                code = f"walk-{meters}" + ("-sh" if short else "") if meters in (2000, 3000, 5000, 10000, 20000) else None
            else:
                code = f"run-{meters}"
        elif w:
            code = f"walk-{w.group(1)}km"
    if code and short and (code.startswith("run-") and code not in ("run-50", "run-60", "run-150") or code.startswith("steeple-")):
        code += "-sh"
    if code == "combined-7" and "Short Track" in name:
        code = "combined-7-sh"
    if m and code:
        value = m.group(1).replace(".", ",")
        unit = {"kg": "кг", "g": "г", "cm": "см"}[m.group(2)]
        note = f"{THROW_RU.get(code, 'барьеры')} {value} {unit}".replace(",0 см", " см")
    if old and code == "javelin":
        code, note = "javelin-old", ""        # отдельный вид: свой ЛР, без очков WA
    return code, note


def _mark(text: str) -> str:
    return re.sub(r"[=*#]|\s+.*$", "", (text or "").strip())


@dataclass
class Report:
    stats: Counter = field(default_factory=Counter)
    differences: list = field(default_factory=list)


def _discipline_map():
    return {d.code: d for d in Discipline.objects.all()}


@transaction.atomic
def import_profile(athlete: Athlete, data: dict) -> Report:
    report = Report()
    disciplines = _discipline_map()
    basic = data.get("basic") or {}
    # ссылка, латиница, сверка даты рождения
    athlete.wa_url = data.get("url", athlete.wa_url)
    if not athlete.last_name_lat and basic.get("familyName"):
        athlete.last_name_lat = basic["familyName"].title()
    if not athlete.first_name_lat and basic.get("givenName"):
        athlete.first_name_lat = basic["givenName"]
    athlete.save(update_fields=["wa_url", "last_name_lat", "first_name_lat"])
    wa_birth = wa_date(basic.get("birthDate") or "")
    if wa_birth and wa_birth != athlete.birth_date:
        report.differences.append(("дата рождения", f"у нас {athlete.birth_date:%d.%m.%Y}", f"WA {wa_birth:%d.%m.%Y}"))

    # достижения: заменяются целиком
    athlete.achievements.filter(source=SOURCE).delete()
    for honour in data.get("honours") or []:
        category = CATEGORIES.get(honour["categoryName"], honour["categoryName"])
        for r in honour["results"]:
            day = wa_date(r["date"])
            if not day:
                continue
            code, _ = discipline_code(r["discipline"], bool(r.get("indoor")))
            Achievement.objects.create(
                athlete=athlete, category=category, competition=r.get("competition") or "", venue=r.get("venue") or "",
                date=day, discipline=disciplines.get(code), discipline_name=r["discipline"],
                place=(r.get("place") or "").rstrip("."), mark=_mark(r.get("mark")), wind=str(r.get("wind") or ""))
            report.stats["достижений"] += 1

    # результаты: СБ по сезонам, старты последнего сезона, ЛР
    items = []
    for prog in data.get("progression") or []:
        for r in prog["results"]:
            items.append((prog["discipline"], bool(prog.get("indoor")), r, "сезон"))
    for year, events in (data.get("years") or {}).items():
        for ev in events:
            for r in ev["results"]:
                items.append((ev["discipline"], bool(ev.get("indoor")) or "(i)" in (r.get("venue") or ""), r, "старт"))
    for r in (data.get("pb") or {}).get("results", []):
        items.append((r["discipline"], bool(r.get("indoor")) or "(i)" in (r.get("venue") or ""), r, "ЛР"))

    seen = set()
    for name, indoor, r, kind in items:
        day = wa_date(r.get("date") or "")
        code, note = discipline_code(name, indoor or "(i)" in (r.get("venue") or ""))
        discipline = disciplines.get(code)
        mark = _mark(r.get("mark"))
        if not day or not discipline or not mark or r.get("notLegal"):
            report.stats["не перенесено (вид/дата)"] += 1
            continue
        try:
            value = parse_result(mark, discipline.unit)
        except ValueError:
            report.stats["не перенесено (результат)"] += 1
            continue
        key = (discipline.pk, day, value)
        if key in seen:
            continue
        seen.add(key)
        ours = list(ProtocolResult.objects.filter(athlete=athlete, discipline=discipline,
                                                  date__range=(day - timedelta(days=1), day + timedelta(days=1)))
                    .exclude(value=None))
        if any(o.value == value for o in ours):
            report.stats["уже есть в базе"] += 1
            continue
        if ours and kind != "ЛР":
            report.differences.append((f"{discipline.name} {day:%d.%m.%Y}", "у нас " + ", ".join(o.result for o in ours),
                                       f"WA {mark}"))
        wind = None
        try:
            wind = Decimal(str(r.get("wind"))) if r.get("wind") not in (None, "") else None
        except ArithmeticError:
            wind = None
        place = re.match(r"(\d+)", r.get("place") or "")
        ProtocolResult.objects.create(
            athlete=athlete, discipline=discipline, result=mark, value=value, wind=wind, date=day,
            competition=(r.get("competition") or r.get("venue") or "")[:250], event_label=f"WA: {name}"[:150],
            round=("квалификация" if discipline.group in FIELD_GROUPS and ROUNDS.get(r.get("race") or "") == "забеги"
                   else ROUNDS.get(r.get("race") or "", "")), place=int(place.group(1)) if place and kind == "старт" else None,
            implement=note, source=SOURCE)
        report.stats["добавлено результатов WA"] += 1

    rebuild_bests(athlete_ids=[athlete.pk])
    # сверка СБ по сезонам: у нас против WA
    for prog in data.get("progression") or []:
        code, _ = discipline_code(prog["discipline"], bool(prog.get("indoor")))
        discipline = disciplines.get(code)
        if not discipline:
            continue
        for r in prog["results"]:
            ours = SeasonBest.objects.filter(athlete=athlete, discipline=discipline, season=int(r["season"])).first()
            if ours and _mark(ours.result) != _mark(r["mark"]):
                report.differences.append((f"СБ {r['season']} {discipline.name}", f"у нас {ours.result}", f"WA {r['mark']}"))
    return report
