"""Утверждённые результаты соревнований портала → результаты в карточках спортсменов (ProtocolResult).

Карточка, ЛР/СБ, топ по очкам WA и аналитика читают только ProtocolResult. Соревнования портала пишут результаты
в забеги (HeatEntry), поэтому после утверждения вида секретарём они копируются сюда, а при снятии утверждения
убираются. Строки вида помечены source «portal:<соревнование>:<вид>»: повторный перенос заменяет их целиком.
Эстафеты и многоборья не переносятся (в карточке у них другой вид строк)."""

from __future__ import annotations

from collections import Counter
from datetime import date

from django.db import transaction
from django.utils import timezone

from ..models import Athlete, ProtocolResult
from . import protocol_results as pr

PREFIX = "portal:"
FIELD = ("jump_h", "jump_v", "throw")
# Верхний возраст группы соревнований в год старта: по нему снаряд и барьеры (один вид — один вес)
GROUP_AGE = {"U14": 13, "U16": 15, "U18": 17, "U20": 19}


def source_of(event) -> str:
    return f"{PREFIX}{event.competition_id}:{event.pk}"


def _round_label(event, rnd: int) -> str:
    """Раунд как в архиве: пусто у вида в один круг; забеги / полуфинал / финал; в технике квалификация / финал."""
    from apps.protocols.models import Heat

    if not event.multi_round:
        return ""
    if rnd == Heat.Round.FINAL:
        return "финал"
    if event.discipline.group in FIELD:
        return "квалификация"
    return "полуфинал" if rnd == Heat.Round.SEMI else "забеги"


def _day(heat, event) -> date:
    when = heat.start_at or event.start_at
    return timezone.localtime(when).date() if when else event.competition.start_date


def _implement(event, athlete: Athlete, day: date) -> str:
    """Снаряд и барьеры по группе соревнований, а не по возрасту спортсмена: младший в старшей группе бросает
    снаряд группы. Вес, указанный у вида (CompetitionEvent.implement, если поле есть), главнее нормы группы."""
    category = event.age_group.category
    weight = getattr(event, "implement", "") or ""
    if category == "MAS":                    # ветераны: снаряд и барьеры по своей 5-летней группе (WMA)
        return masters_note(event.discipline.code, athlete.sex, athlete.birth_date, day, event.competition.is_indoor)
    top = GROUP_AGE.get(category)
    if top is None:                          # взрослые и U23: взрослый снаряд
        return pr.implement_note(event.discipline.code, athlete.sex, athlete.birth_date, day, weight, adult=True)
    return pr.implement_note(event.discipline.code, athlete.sex, date(day.year - top, 1, 1), day, weight)


# Взрослая высота барьеров, см: если у ветерана та же — пометки нет (результат идёт во взрослый ЛР)
ADULT_HURDLE_CM = {("hurdles-60", "M"): 106.7, ("hurdles-110", "M"): 106.7, ("hurdles-400", "M"): 91.4,
                   ("hurdles-60", "F"): 84, ("hurdles-100", "F"): 84, ("hurdles-400", "F"): 76.2,
                   ("steeple-3000", "M"): 91.4, ("steeple-3000", "F"): 76.2}


def masters_note(code: str, sex: str, birth: date | None, day: date, indoor: bool = False) -> str:
    """Пометка снаряда ветерана в карточке, в формате архива: «ядро 5 кг (U18)», «барьеры 99,1 см (U20)».
    Пусто — взрослый снаряд. Метание веса всегда с весом: взрослого веса у этого вида нет."""
    from apps.scoring.services import masters as M

    text = M.implement(sex, code, M.age_on(birth, day), indoor)
    if not text:
        return ""
    code = code.removesuffix("-sh")
    if ", " in text:                                    # барьеры: «100 м, 84 см»
        cm = float(text.split(", ")[1].removesuffix(" см").replace(",", "."))
        adult = ADULT_HURDLE_CM.get((code, sex))
        if adult is not None and abs(adult - cm) < 0.05:
            return ""
        same = [g for g, v in pr.HURDLE_CM.get((code, sex), {}).items() if abs(v - cm) < 0.05]
        tail = same[-1] if same else ""
        return f"барьеры {cm:g} см".replace(".", ",") + (f" ({tail})" if tail else "")
    value, unit = text.split()
    kg = float(value.replace(",", ".")) / (1000 if unit == "г" else 1)
    if code == "weight-throw":
        return f"вес {text}"
    adult = pr.ADULT_KG.get((code, sex))
    if adult is None or abs(adult - kg) < 0.001:
        return ""
    return pr.throw_text(code, sex, kg)


def rows_for_event(event) -> list[ProtocolResult]:
    """Строки карточек по утверждённым кругам вида (несохранённые). Место — итоговое (финал, затем выбывшие
    в предыдущих кругах) у последнего круга спортсмена; у ранних кругов финалистов места нет."""
    from apps.scoring.services import standings

    group = event.discipline.group
    if group in ("relay", "combined") or not event.results_official_at:
        return []
    heats = standings._event_heats(event)
    partial = bool(event.multi_round and event.official_round and any(h.round > event.official_round for h in heats))
    if partial:                      # утверждены только ранние круги: места в забегах, следующий круг не берём
        heats = [h for h in heats if h.round <= event.official_round]
        places = {i.pk: i.place for h in heats for i in h.entries.all()}
    else:
        places = {i.pk: i.place for i in standings.overall_items(event)}
    source, name = source_of(event), event.competition.name[:250]
    out = []
    for heat in heats:
        for item in heat.entries.all():
            athlete = item.athlete
            if athlete.status == Athlete.Status.GUEST:
                continue
            text = (item.status or item.result or "").replace("*", "").strip()
            if not text:
                continue                                         # не начинал и без отметки
            value = None if item.status or item.result_value is None else item.result_value
            if value is None and not item.status and text != "NM":
                continue
            day = _day(heat, event)
            out.append(ProtocolResult(
                athlete=athlete, discipline=event.discipline, result=text[:20], value=value,
                wind=item.wind if value is not None else None, date=day, competition=name,
                event_label=event.full_label[:150], round=_round_label(event, heat.round),
                place=None if item.status else places.get(item.pk), implement=_implement(event, athlete, day),
                source=source))
    return out


@transaction.atomic
def sync_event(event, *, dry_run: bool = False) -> Counter:
    """Заменяет строки вида в карточках по текущим утверждённым результатам (или убирает, если не утверждён)
    и пересчитывает ЛР и СБ затронутых спортсменов. Строка, которая уже есть из другого источника
    (тот же старт загружен из PDF), не дублируется."""
    stats = Counter()
    source = source_of(event)
    old = ProtocolResult.objects.filter(source=source)
    touched = set(old.values_list("athlete_id", flat=True))
    rows = rows_for_event(event)
    ids = {r.athlete_id for r in rows}
    other = set(ProtocolResult.objects.filter(athlete_id__in=ids, discipline=event.discipline)
                .exclude(source=source).values_list("athlete_id", "date", "result"))
    new, seen = [], set()
    for r in rows:
        key = (r.athlete_id, r.date, r.result, r.round)
        if (r.athlete_id, r.date, r.result) in other:
            stats["уже есть из другого протокола"] += 1
        elif key in seen:
            stats["повтор"] += 1
        else:
            seen.add(key)
            new.append(r)
    stats["было"] = old.count()
    stats["строк"] = len(new)
    if dry_run:
        return stats
    old.delete()
    ProtocolResult.objects.bulk_create(new)
    touched |= ids
    if touched:
        stats.update(pr.rebuild_bests(touched))
        from .veterans import forget

        forget()                                    # раздел «Ветераны» строится по карточкам
    return stats


def sync_competition(competition, *, dry_run: bool = False) -> Counter:
    stats = Counter()
    for event in competition.events.select_related("discipline", "age_group", "competition"):
        stats.update(sync_event(event, dry_run=dry_run))
    return stats


def sync_event_safely(event) -> None:
    """Для вьюх: перенос не должен мешать утверждению. Ошибка пишется в лог."""
    import logging

    try:
        sync_event(event)
    except Exception:  # noqa: BLE001
        logging.getLogger(__name__).exception("перенос результатов вида %s в карточки", event.pk)
