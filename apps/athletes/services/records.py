"""Рекорды Республики Беларусь (bfla.eu/record): разбор названий видов, загрузка, рекорд для вида соревнования."""

import re
from datetime import date, datetime
from decimal import Decimal

from apps.competitions.models import Discipline
from apps.entries.services.validation import parse_result

from ..models import NationalRecord

# какой список рекордов берётся для возрастной группы соревнования
# у U16 своего списка нет: показывается рекорд U18
CATEGORY_FOR_AGE = {"SEN": "RB", "U23": "U23", "U20": "U20", "U18": "U18", "U16": "U18"}
FIELD = {"прыжок в высоту": "high-jump", "прыжок с шестом": "pole-vault", "прыжок в длину": "long-jump",
         "тройной прыжок": "triple-jump", "толкание ядра": "shot-put", "метание диска": "discus",
         "метание молота": "hammer", "метание копья": "javelin"}


def parse_discipline(name: str, sex: str = "M") -> tuple[str | None, str, bool]:
    """«110м с барьерами (0.99)» → (hurdles-110, «0.99», False). Код None, если такого вида у нас нет."""
    text = " ".join(name.split())
    short = "(ш/т)" in text
    text = text.replace("(ш/т)", "").strip()
    match = re.search(r"\(([^)]*)\)", text)
    variant = match.group(1).strip() if match else ""
    base = re.sub(r"\([^)]*\)", "", text).strip()

    code = None
    if base in FIELD:
        code = FIELD[base]
    elif (m := re.fullmatch(r"(\d+)м", base)):
        code = f"run-{m.group(1)}" + ("-sh" if short else "")
    elif (m := re.fullmatch(r"(\d+)м с барьерами", base)):
        code = f"hurdles-{m.group(1)}"
    elif (m := re.fullmatch(r"(\d+)м с препятствиями", base)):
        code = f"steeple-{m.group(1)}"
    elif (m := re.fullmatch(r"спортивная ходьба (\d+)(км|м)", base)):
        meters = int(m.group(1)) * (1000 if m.group(2) == "км" else 1)
        # «км» — шоссе (walk-10km), «м» — стадион (walk-10000), «(ш/т)» — манеж (walk-10000-sh)
        code = (f"walk-{meters}-sh" if short else f"walk-{meters}" if m.group(2) == "м"
                else f"walk-{meters // 1000}km" if meters % 1000 == 0 else None)
    elif (m := re.fullmatch(r"(\d+)-борье", base)):
        code = f"combined-{m.group(1)}" + ("-sh" if short else "")
    elif (m := re.fullmatch(r"эстафета (\d)х(\d+)м", base)):
        mixed = "mixed-" if sex == "X" else ""
        code = f"relay-{mixed}{m.group(1)}x{m.group(2)}" + ("-sh" if short else "")
    return code, variant, short


def parse_date(text: str) -> date | None:
    try:
        return datetime.strptime(text.strip(), "%d.%m.%Y").date()
    except ValueError:
        return None


def import_records(rows: list[dict]) -> tuple[int, int, list[str]]:
    """Список из tools/fetch_records.py → база. Возвращает (создано, обновлено, виды без соответствия)."""
    disciplines = {d.code: d for d in Discipline.objects.all()}
    created = updated = 0
    unmatched: set[str] = set()
    for row in rows:
        code, variant, short = parse_discipline(row["discipline"], row["sex"])
        discipline = disciplines.get(code) if code else None
        if discipline is None:
            unmatched.add(row["discipline"])
        text = re.sub(r"\s*\([^)]*\)\s*$", "", row["result"]).strip()  # «1:45.9 (р/х)» → ручной хронометраж
        value = None
        if discipline is not None:
            try:
                value = parse_result(text, discipline.unit)
            except ValueError:
                value = None
        _, new = NationalRecord.objects.update_or_create(
            category=row["category"], sex=row["sex"], source_name=row["discipline"],
            defaults={"discipline": discipline, "variant": variant, "short_track": short, "result": row["result"],
                      "value": value, "athletes": row["athletes"], "date": parse_date(row["date"]),
                      "place": row["place"]})
        created += new
        updated += not new
    return created, updated, sorted(unmatched)


def record_for_event(event) -> NationalRecord | None:
    """Рекорд РБ для вида: по возрасту группы (взрослые, U23, U20, U18; у U16 рекорд U18); у U14 рекорда нет."""
    category = CATEGORY_FOR_AGE.get(event.age_group.category)
    if category is None:
        return None
    candidates = list(NationalRecord.objects.filter(category=category, sex=event.sex, discipline=event.discipline)
                      .order_by("variant", "id"))
    return candidates[0] if candidates else None


def record_text(record: NationalRecord | None) -> str:
    """«10.27 Корнелюк Сергей 28.05.1994»"""
    if record is None:
        return ""
    parts = [record.result.strip(), record.athletes.strip(), f"{record.date:%d.%m.%Y}" if record.date else ""]
    return " ".join(p for p in parts if p)


# сколько лет исполняется в сезоне самым старшим в группе: U18 → 17
MAX_AGE = {"U14": 13, "U16": 15, "U18": 17, "U20": 19, "U23": 22}


def record_label(record: NationalRecord | None) -> str:
    """Рекорд только у взрослых; у возрастных списков высшее национальное достижение: «Высшее национальное
    достижение РБ U18»."""
    if record is None or record.category == "RB":
        return "Рекорд РБ"
    if record.category == "VND":
        return "Высшее национальное достижение РБ"
    return f"Высшее национальное достижение РБ {record.category}"


def oldest_birth_year(event) -> int | None:
    """Самый ранний год рождения, который входит в группу вида; None у взрослых."""
    group = event.age_group
    if group.category == "SEN":
        return None
    if group.birth_year_from:
        return group.birth_year_from
    age = MAX_AGE.get(group.category)
    return event.competition.start_date.year - age if age else None


def season_best_text(event) -> str:
    """Лучший результат вида в сезоне соревнования среди спортсменов базы этой возрастной группы (и младше):
    «6.62 Иванов Иван»."""
    from django.core.cache import cache

    # Запрос тяжёлый (вся таблица СБ сезона), а онлайн открывают сотни раз в минуту: держим ответ 10 минут
    key = f"sbtext:{event.discipline_id}:{event.competition.start_date.year}:{oldest_birth_year(event)}:{event.sex}"
    text = cache.get(key)
    if text is None:
        text = _season_best_text(event)
        cache.set(key, text, 600)
    return text


def _season_best_text(event) -> str:
    from apps.athletes.models import SeasonBest

    query = SeasonBest.objects.filter(discipline=event.discipline, season=event.competition.start_date.year,
                                      value__isnull=False).select_related("athlete")
    oldest = oldest_birth_year(event)
    if oldest:
        query = query.filter(athlete__birth_date__year__gte=oldest)
    if event.sex in ("M", "F"):
        query = query.filter(athlete__sex=event.sex)
    best = query.order_by("value" if event.discipline.lower_is_better else "-value").first()
    if best is None:
        return ""
    return f"{best.result.strip()} {best.athlete.full_name}"


def athlete_bests(event, athlete_ids) -> tuple[dict, dict]:
    """ЛР и СБ спортсменов в этом виде: строки как в протоколе. СБ за сезон соревнования."""
    from apps.athletes.models import PersonalBest, SeasonBest

    ids = list(athlete_ids)
    pb = {p.athlete_id: p.result.strip() for p in PersonalBest.objects.filter(athlete_id__in=ids,
                                                                              discipline=event.discipline)}
    sb = {s.athlete_id: s.result.strip() for s in SeasonBest.objects.filter(
        athlete_id__in=ids, discipline=event.discipline, season=event.competition.start_date.year)}
    return pb, sb


def records_box(event, record) -> list[dict]:
    """Рамка на первом листе стартового протокола: рекорд РБ и лучший результат сезона, прочерк если данных нет."""
    if record is not None:
        row = {"label": record_label(record), "result": record.result.strip() or "—", "holder": record.athletes.strip(),
               "date": f"{record.date:%d.%m.%Y}" if record.date else ""}
    else:
        row = {"label": "Рекорд РБ", "result": "—", "holder": "", "date": ""}
    best = season_best_text(event)
    if best:
        result, _, holder = best.partition(" ")
        season = {"label": season_label(event), "result": result, "holder": holder, "date": ""}
    else:
        season = {"label": season_label(event), "result": "—", "holder": "", "date": ""}
    return [row, season]


def season_label(event) -> str:
    """«Лучший результат сезона» у взрослых, «Лучший результат сезона U18» у групп."""
    category = event.age_group.category
    return "Лучший результат сезона" + ("" if category == "SEN" else f" {category}")
