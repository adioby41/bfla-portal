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


SNAPSHOT_VERSION = 2


def _snapshot(event) -> dict:
    """Рекорд РБ и СБ вида на 00:00 дня соревнований: считаются один раз в день и хранятся у вида.
    До соревнований считаются каждый раз (данные ещё меняются), после — остаётся снимок последнего дня."""
    from django.utils import timezone

    today = timezone.localdate()
    comp = event.competition
    if today < comp.start_date:
        return _make_snapshot(event, today)
    day = min(today, comp.end_date or comp.start_date)
    snap = event.bests_snapshot or {}
    fresh = snap.get("v") == SNAPSHOT_VERSION        # v2: СБ только среди спортсменов Беларуси
    if fresh and (snap.get("day") == day.isoformat() or (today > day and snap.get("day"))):
        return snap
    snap = _make_snapshot(event, day)
    event.bests_snapshot = snap
    type(event).objects.filter(pk=event.pk).update(bests_snapshot=snap)
    return snap


def _make_snapshot(event, day) -> dict:
    record = record_for_event(event)
    sb_value, sb_text = _season_best_from_base(event, before=day)
    rec_value = None if record is None else record.value
    if record is not None and rec_value is None and record.result.strip():
        try:
            rec_value = parse_result(record.result.replace("*", ""), event.discipline.unit)
        except (ValueError, ArithmeticError):
            rec_value = None
    return {"day": day.isoformat(), "v": SNAPSHOT_VERSION,
            "record": {"text": record_text(record), "value": None if rec_value is None else str(rec_value)},
            "sb": {"text": sb_text, "value": None if sb_value is None else str(sb_value)}}


def _better_here(event, value: str | None):
    """Результат этого вида на этих соревнованиях, если он лучше value: (значение, «6.62 Иванов Иван») или None."""
    here = _best_here(event)
    if here is None:
        return None
    if value is None:
        return here
    lower = event.discipline.lower_is_better
    return here if (here[0] < Decimal(value) if lower else here[0] > Decimal(value)) else None


def season_best_text(event) -> str:
    """Лучший результат вида в сезоне среди спортсменов базы этой возрастной группы (и младше), «6.62 Иванов Иван»:
    на 00:00 дня соревнований, а если на этих соревнованиях показали лучше — этот результат."""
    sb = _snapshot(event).get("sb") or {}
    better = _better_here(event, sb.get("value"))
    return better[1] if better else sb.get("text", "")


def shown_record_text(event) -> str:
    """Рекорд РБ в шапке вида: на 00:00 дня соревнований; побили на этих соревнованиях — новый результат."""
    rec = _snapshot(event).get("record") or {}
    if rec.get("value") is None:
        return rec.get("text", "")
    better = _better_here(event, rec.get("value"))
    if better:
        return f"{better[1]} {event.competition.start_date:%d.%m.%Y}"
    return rec.get("text", "")


def belarus_q(prefix: str = "athlete__", on=None):
    """Спортсмены Беларуси: принадлежность — область или г.Минск (или «Беларусь» у сборников без области),
    не закончил выступать за Беларусь к дате on. Иностранцы и участники без карточки рекорд и СБ не устанавливают."""
    from django.db.models import Q

    from apps.accounts.models import Region

    q = ~Q(**{f"{prefix}region__kind": Region.Kind.COUNTRY}) | Q(**{f"{prefix}region__name": "Беларусь"})
    q &= ~Q(**{f"{prefix}status": "guest"})
    if on is not None:
        q &= Q(**{f"{prefix}left_on__isnull": True}) | Q(**{f"{prefix}left_on__gt": on})
    return q


def _best_here(event):
    """Лучший результат вида на этих соревнованиях: (значение, «6.62 Иванов Иван») или None.
    Без статуса (DNS, DQ…) и без попутного ветра больше +2,0."""
    from apps.protocols.models import HeatEntry

    if event.discipline.group == "relay":
        return None
    query = (HeatEntry.objects.filter(heat__event=event, result_value__isnull=False, status="")
             .exclude(wind__gt=Decimal("2.0")).filter(belarus_q(on=event.competition.start_date))
             .select_related("athlete"))
    if not event.competition.is_open_mode:
        # с заявками зрители видят результаты только после утверждения секретарём: неутверждённые не считаем
        if not event.results_official_at:
            return None
        if event.multi_round:
            if event.official_round is None:
                return None
            query = query.filter(heat__round__lte=event.official_round)
    best = query.order_by("result_value" if event.discipline.lower_is_better else "-result_value").first()
    if best is None:
        return None
    return best.result_value, f"{(best.result or '').replace('*', '').strip()} {best.athlete.full_name}"


def _season_best_from_base(event, before=None) -> tuple:
    from apps.athletes.models import SeasonBest

    query = SeasonBest.objects.filter(discipline=event.discipline, season=event.competition.start_date.year,
                                      value__isnull=False).filter(belarus_q(on=event.competition.start_date))
    query = query.select_related("athlete")
    if before is not None:
        query = query.filter(date__lt=before)          # на 00:00 дня соревнований
    oldest = oldest_birth_year(event)
    if oldest:
        query = query.filter(athlete__birth_date__year__gte=oldest)
    if event.sex in ("M", "F"):
        query = query.filter(athlete__sex=event.sex)
    best = query.order_by("value" if event.discipline.lower_is_better else "-value").first()
    if best is None:
        return None, ""
    return best.value, f"{best.result.strip()} {best.athlete.full_name}"


def athlete_bests(event, athlete_ids) -> tuple[dict, dict]:
    """ЛР и СБ спортсменов в этом виде: строки как в протоколе. СБ за сезон соревнования."""
    from apps.athletes.models import PersonalBest, SeasonBest

    ids = list(athlete_ids)
    pbs = {p.athlete_id: p for p in PersonalBest.objects.filter(athlete_id__in=ids, discipline=event.discipline)}
    sbs = {s.athlete_id: s for s in SeasonBest.objects.filter(
        athlete_id__in=ids, discipline=event.discipline, season=event.competition.start_date.year)}
    by_kg = implement_bests(event, ids)
    if by_kg is not None:                 # метания: ЛР и СБ тем снарядом, которым бросают здесь
        pbs, sbs = by_kg
    lower = event.discipline.lower_is_better
    pb = {a: _shown_pb(p, sbs.get(a), lower).result.strip() for a, p in pbs.items()}
    sb = {a: s.result.strip() for a, s in sbs.items()}
    return pb, sb


def _shown_pb(pb, sb, lower: bool):
    """ЛР для показа рядом с СБ: не хуже СБ. В базе ЛР хранится на самом «взрослом» снаряде, а СБ сезона может быть
    на юношеском (Бушунова: ЛР 58.46 «взрослым» молотом, СБ 61.61 молотом 3 кг) — тогда показываем СБ."""
    return pb_or_sb(pb, sb, lower, value=lambda b: b.value)


def pb_or_sb(pb, sb, lower: bool, value=lambda v: v):
    """Лучшее из ЛР и СБ (СБ не может быть лучше ЛР). None — нет значения."""
    if sb is None or value(sb) is None:
        return pb
    if pb is None or value(pb) is None:
        return sb
    return sb if (value(sb) < value(pb) if lower else value(sb) > value(pb)) else pb


def records_box(event, record) -> list[dict]:
    """Рамка на первом листе стартового протокола: рекорд РБ и лучший результат сезона, прочерк если данных нет."""
    rec = _snapshot(event).get("record") or {}
    better = _better_here(event, rec.get("value")) if rec.get("value") is not None else None
    if record is not None and better:
        result, _, holder = better[1].partition(" ")
        row = {"label": record_label(record), "result": result, "holder": holder,
               "date": f"{event.competition.start_date:%d.%m.%Y}"}
    elif record is not None:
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


def event_kg(event) -> float | None:
    """Вес снаряда на этом виде, кг: из вида («600 г»), иначе обычный для группы (взрослым — взрослый). None — не метание."""
    from .protocol_results import ADULT_KG, AGE_KG, _parse_kg

    key = (event.discipline.code.removesuffix("-sh"), event.sex)
    if key not in ADULT_KG:
        return None
    kg = _parse_kg(getattr(event, "implement", "") or "")
    if kg:
        return kg
    return AGE_KG[key].get(event.age_group.category, ADULT_KG[key])


def implement_bests(event, athlete_ids):
    """Метания: ЛР и СБ (сезон соревнований) из результатов протоколов тем же весом снаряда, что на этом виде,
    до начала соревнований. ЛР в базе хранится на самом «взрослом» снаряде, а юноши бросают свой — сравнивать
    нужно с тем же весом. Спортсмен без результатов в этом виде в протоколах (например, ЛР с WA) — как в базе.
    None — не метание."""
    from .protocol_results import ADULT_KG, _parse_kg
    from apps.athletes.models import PersonalBest, ProtocolResult, SeasonBest

    kg = event_kg(event)
    if kg is None:
        return None
    adult = ADULT_KG[(event.discipline.code.removesuffix("-sh"), event.sex)]
    ids = list(athlete_ids)
    start, lower = event.competition.start_date, event.discipline.lower_is_better
    rows = ProtocolResult.objects.filter(athlete_id__in=ids, discipline=event.discipline).exclude(value=None)
    seen, pbs, sbs = set(), {}, {}
    for r in rows.order_by("date", "pk"):
        seen.add(r.athlete_id)
        if r.date >= start or abs((_parse_kg(r.implement) or adult) - kg) > 0.001:
            continue
        pbs[r.athlete_id] = pb_or_sb(pbs.get(r.athlete_id), r, lower, value=lambda b: b.value)
        if r.date.year == start.year:
            sbs[r.athlete_id] = pb_or_sb(sbs.get(r.athlete_id), r, lower, value=lambda b: b.value)
    rest = [a for a in ids if a not in seen]
    if rest:
        pbs.update({p.athlete_id: p for p in PersonalBest.objects.filter(athlete_id__in=rest, discipline=event.discipline)})
        sbs.update({s.athlete_id: s for s in SeasonBest.objects.filter(athlete_id__in=rest, discipline=event.discipline,
                                                                         season=start.year)})
    return pbs, sbs
