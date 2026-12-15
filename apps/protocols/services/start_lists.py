"""Формирование стартовых протоколов по заявкам и выгрузка в Lynx."""

import random
from dataclasses import replace
from datetime import timedelta

from django.db import transaction
from django.utils import timezone

from apps.competitions.models import Competition, CompetitionEvent, Discipline
from apps.entries.models import Entry, EntryRow
from apps.lynx.services.evt import FIELD_CODE, FIELD_PREFIX, EvtAthlete, EvtHeat, EvtRelayTeam, render_evt

from ..models import Heat, HeatEntry
from .naming import event_titles
from .seeding import BibPerson, Starter, assign_bibs, plan_event

def default_lanes(event: CompetitionEvent) -> int | None:
    """Число дорожек в жеребьёвке. Если у соревнования выбран спортивный объект, берётся его число дорожек:
    стадион (лежит до 800 м), манеж: прямая для 60 м и 60 м с/б, круг для 200-400 м.
    Без объекта: 60 м 8 дорожек; шорт-трек до 400 м 6; стадион до 800 м 8."""
    d = event.discipline
    if d.group not in ("run", "hurdles") or not d.distance_m:
        return None
    arena = event.competition.arena
    if arena is not None:
        if arena.kind == "indoor":
            if d.distance_m <= 60:
                return arena.straight_lanes
            return arena.oval_lanes if d.distance_m <= 400 else None
        return arena.lanes if d.distance_m <= 800 else None
    if d.distance_m == 60:
        return 8
    if d.short_track:
        return 6 if d.distance_m <= 400 else None
    return 8 if d.distance_m <= 800 else None


def event_lanes(event: CompetitionEvent) -> int | None:
    """Дорожек в виде с учётом настройки секретаря (Дима, 11.12.2026: 500–800 м по дорожкам или общим стартом).
    event.lanes: пусто — по умолчанию для дисциплины и объекта, 0 — общий старт, число — по дорожкам."""
    if event.lanes is not None:
        return event.lanes or None
    return default_lanes(event)


def lane_choice(event: CompetitionEvent) -> int | None:
    """Сколько дорожек дать при выборе «по дорожкам», если по умолчанию вид бежит общим стартом."""
    lanes = default_lanes(event)
    if lanes:
        return lanes
    arena = event.competition.arena
    if arena is not None:
        return (arena.oval_lanes if arena.kind == "indoor" else arena.lanes) or None
    return 6 if event.competition.is_indoor else 8


def default_per_heat(event: CompetitionEvent) -> int | None:
    d = event.discipline
    if d.group in ("run", "steeple") and d.distance_m and d.distance_m <= 1500:
        return 12 if d.distance_m <= 1000 else 15
    return None


def start_rows(competition: Competition):
    """Строки, которые идут в старт: отправленные заявки, не отклонённые и не снятые."""
    return (
        EntryRow.entered(competition)
        .select_related("athlete__region", "event__discipline")
    )


def event_regions(competition: Competition, rows: list[EntryRow]) -> EntryRow:
    """Строки одного спортсмена в одном виде (заявки разных организаций) → строка для старта с принадлежностью вида.

    Спортсмена с двумя областями могут заявить обе области или одна; одна может заявить лично, другая в команду.
    В протоколе всегда обе области, не заявившая — «л»; очки только за «к». Ручную правку секретаря не трогаем."""
    if rows[0].event.discipline.group == Discipline.Group.RELAY:
        return rows[0]
    athlete = rows[0].athlete
    order = [athlete.region_id, athlete.region2_id]
    by_region = {}
    for r in rows:
        org = r.entry.organization
        if org.kind == "region_team" and org.region_id in order and org.region_id not in by_region:
            by_region[org.region_id] = r
    kept = by_region.get(order[0]) or by_region.get(order[1]) or rows[0]
    if (competition.affiliation_mode == "school" or kept.region_manual or not athlete.region2_id
            or not athlete.second_region_active(competition.start_date) or not by_region):
        return kept
    # в протоколе всегда обе области; не заявившая — «л», очки только за «к» (вторая всегда ×0,5)
    parts = [by_region[pk].participation if pk in by_region else EntryRow.Participation.PERSONAL for pk in order]
    new = (order[0], order[1], parts[0], parts[1])
    if (kept.region_id, kept.region2_id, kept.region_part, kept.region2_part) != new:
        kept.region_id, kept.region2_id, kept.region_part, kept.region2_part = new
        kept.save(update_fields=["region", "region2", "region_part", "region2_part"])
    return kept


def number_events(competition: Competition):
    """Номера видов для Lynx по расписанию, если ещё не заданы."""
    events = list(competition.events.select_related("discipline").order_by("start_at", "discipline__sort_order", "id"))
    used = {e.lynx_number for e in events if e.lynx_number}
    number = 1
    for event in events:
        if event.lynx_number:
            continue
        while number in used:
            number += 1
        event.lynx_number = number
        used.add(number)
        event.save(update_fields=["lynx_number"])


def give_bibs(competition: Competition, start: int | None = None):
    start = start or competition.bib_from or 1
    rows = list(start_rows(competition))
    taken = {r.athlete_id: r.bib for r in rows if r.bib}
    people = [BibPerson(r.athlete_id, r.athlete.region.sort_order, r.athlete.region.name, r.athlete.last_name,
                        r.athlete.first_name) for r in rows]
    bibs = assign_bibs(people, start=start, taken=taken, end=competition.bib_to)
    for row in rows:
        if row.bib != bibs[row.athlete_id]:
            row.bib = bibs[row.athlete_id]
            row.save(update_fields=["bib"])


@transaction.atomic
def build_event(event: CompetitionEvent, rows: list[EntryRow], rng: random.Random) -> list[Heat]:
    """Пересобирает старт вида: забеги, дорожки или порядок выступления."""
    event.heats.all().delete()
    if not rows:
        return []
    discipline = event.discipline
    lanes = event_lanes(event)
    per_heat = event.per_heat or default_per_heat(event)
    by_key = {r.id: r for r in rows}
    plans = plan_event([Starter(key=r.id, seed=r.seed_value, athlete_id=r.athlete_id) for r in rows],
                       lower_is_better=discipline.lower_is_better, lanes=lanes, per_heat=per_heat, rng=rng)
    round_ = Heat.Round.HEATS if len(plans) > 1 or event.multi_round else Heat.Round.FINAL
    heats = []
    for plan in plans:
        start_at = event.start_at + timedelta(minutes=event.heat_interval * (plan.number - 1)) if event.start_at else None
        heat = Heat.objects.create(event=event, round=round_, number=plan.number, start_at=start_at)
        HeatEntry.objects.bulk_create([
            HeatEntry(heat=heat, entry_row=by_key[key], athlete_id=by_key[key].athlete_id, position=position)
            for key, position in plan.positions.items()
        ])
        heats.append(heat)
    return heats


def relay_lanes(event: CompetitionEvent) -> int:
    """Дорожек в эстафете: из вида или объекта; без них 8 на стадионе, 6 в манеже и шорт-треке."""
    if event.lanes:
        return event.lanes
    arena = event.competition.arena
    if arena is not None:
        return (arena.oval_lanes if arena.kind == "indoor" else arena.lanes) or 8
    return 6 if event.competition.is_indoor else 8


@transaction.atomic
def build_relay_event(event: CompetitionEvent, rows: list[EntryRow], rng: random.Random) -> list[Heat]:
    """Старт эстафеты: команда это спортсмены одной заявки по этапам; в забеге запись команды привязана к первому этапу."""
    event.heats.all().delete()
    first_legs = [r for r in rows if r.relay_leg == 1]
    if not first_legs:
        return []
    by_key = {r.id: r for r in first_legs}
    plans = plan_event([Starter(key=r.id, seed=None, athlete_id=r.athlete_id) for r in first_legs],
                       lower_is_better=True, lanes=relay_lanes(event), per_heat=None, rng=rng)
    round_ = Heat.Round.HEATS if len(plans) > 1 or event.multi_round else Heat.Round.FINAL
    heats = []
    for plan in plans:
        start_at = event.start_at + timedelta(minutes=event.heat_interval * (plan.number - 1)) if event.start_at else None
        heat = Heat.objects.create(event=event, round=round_, number=plan.number, start_at=start_at)
        HeatEntry.objects.bulk_create([
            HeatEntry(heat=heat, entry_row=by_key[key], athlete_id=by_key[key].athlete_id, position=position)
            for key, position in plan.positions.items()])
        heats.append(heat)
    return heats


def has_results(event: CompetitionEvent) -> bool:
    """В виде уже есть результаты или сформирован следующий круг: пересборка старта их сотрёт."""
    heats = list(event.heats.prefetch_related("entries"))
    if len({h.round for h in heats}) > 1:
        return True
    return any(i.result_value is not None or i.status or i.attempts for h in heats for i in h.entries.all())


def protected_events(competition: Competition) -> list[CompetitionEvent]:
    """Виды, которые «Сформировать старт» не пересобирает: там уже идут результаты."""
    return [e for e in competition.events.select_related("discipline", "age_group", "competition") if has_results(e)]


def blocked_events(competition: Competition) -> list[tuple[CompetitionEvent, list[str]]]:
    """Виды, у которых не настроены правила выхода или подъём высот: старт им не формируется."""
    from .advance import setup_problems

    out = []
    for event in competition.events.select_related("discipline", "age_group", "competition"):
        problems = setup_problems(event)
        if problems:
            out.append((event, problems))
    return out


def start_formed(competition: Competition) -> bool:
    """Старт уже формировали: в соревновании есть хотя бы один забег или поток."""
    return Heat.objects.filter(event__competition=competition).exists()


def unformed_events(competition: Competition) -> list[CompetitionEvent]:
    """Виды с участниками, у которых ещё нет забегов (не были настроены, когда формировали старт)."""
    with_rows = set(start_rows(competition).values_list("event_id", flat=True))
    formed = set(Heat.objects.filter(event__competition=competition).values_list("event_id", flat=True))
    return list(competition.events.filter(pk__in=with_rows - formed).select_related("discipline", "age_group"))


def build_start(competition: Competition, seed: int | None = None, enforce: bool = False,
                only_new: bool = False) -> int:
    """«Сформировать старт»: номера видов, нагрудные номера, забеги по всем видам. Возвращает число забегов.
    enforce: пропускать виды, у которых не настроены правила выхода или подъём высот.
    only_new: не трогать виды, где забеги уже есть (повторное нажатие секретаря досоздаёт только недостающие)."""
    rng = random.Random(seed)
    number_events(competition)
    give_bibs(competition)
    rows_by_event: dict[int, list[EntryRow]] = {}
    groups: dict[tuple[int, int], list[EntryRow]] = {}
    for row in start_rows(competition).select_related("entry__organization", "athlete__region2") \
            .order_by("entry__submitted_at", "id"):
        groups.setdefault((row.athlete_id, row.event_id), []).append(row)
    for (_, event_id), rows in groups.items():
        # Спортсмен в виде один раз; если его заявили обе его области — принадлежность вида по обеим заявкам
        rows_by_event.setdefault(event_id, []).append(event_regions(competition, rows))
    total = 0
    blocked = {e.pk for e, _ in blocked_events(competition)} if enforce else set()
    blocked |= {e.pk for e in protected_events(competition)}     # результаты и следующие круги не трогаем
    if only_new:
        blocked |= set(Heat.objects.filter(event__competition=competition).values_list("event_id", flat=True))
    for event in competition.events.select_related("discipline", "competition"):
        if event.pk in blocked:
            continue
        if event.discipline.group == Discipline.Group.RELAY and not competition.is_open_mode:
            total += len(build_relay_event(event, rows_by_event.get(event.id, []), rng))
            continue
        total += len(build_event(event, rows_by_event.get(event.id, []), rng))
    return total


def joint_heats(heat: Heat) -> list[Heat]:
    """Забег и забеги видов с общим стартом (тот же номер забега, первый круг присоединённого вида): в Lynx это
    один забег основного вида."""
    out, seen = [heat], set()
    for other in (Heat.objects.filter(event__joint_with=heat.event_id, number=heat.number)
                  .select_related("event__discipline").order_by("event_id", "round")):
        if other.event_id not in seen:
            seen.add(other.event_id)
            out.append(other)
    return out


def evt_heats(competition: Competition) -> list[EvtHeat]:
    heats = (
        Heat.objects.filter(event__competition=competition)
        .select_related("event__discipline", "event__age_group")
        .prefetch_related("entries__athlete__region", "entries__athlete__region2", "entries__athlete__school",
                          "entries__entry_row")
        .order_by("start_at", "event__lynx_number", "round", "number")
    )
    result = []
    heats = list(heats)
    joined: dict[tuple, list[Heat]] = {}       # общий старт: забеги присоединённых видов уходят в забег основного
    first_round: dict[int, int] = {}
    for heat in heats:
        first_round[heat.event_id] = min(first_round.get(heat.event_id, heat.round), heat.round)
    for heat in heats:
        if heat.event.joint_with_id and heat.round == first_round[heat.event_id]:
            joined.setdefault((heat.event.joint_with_id, heat.number), []).append(heat)
    for heat in heats:
        event = heat.event
        if event.joint_with_id:
            continue
        _, name = event_titles(event)
        extra = joined.get((event.pk, heat.number), []) if heat.round == first_round[event.pk] else []
        if extra:
            name = " + ".join([name] + [event_titles(h.event)[1] for h in extra])
        prefix = FIELD_PREFIX.get(event.discipline.group, "")
        code = event.discipline.lynx_code.rstrip("0123456789")
        evt = EvtHeat(event_number=event.lynx_number or event.id, round=heat.round, heat=heat.number, name=name,
                      start=timezone.localtime(heat.start_at) if heat.start_at else None,
                      competition_id=competition.id, field_prefix=prefix, field_code=code)
        for item in [i for h in [heat] + extra for i in h.entries.all()]:
            a = item.athlete
            if item.is_relay:
                evt.athletes.append(EvtRelayTeam(bib=item.entry_row.bib, lane=item.position,
                                                 name=f"{a.region.name} {item.entry_row.relay_team or 1}", affiliation=a.region.name))
                continue
            evt.athletes.append(EvtAthlete(bib=item.entry_row.bib, position=item.position, last_name=a.last_name,
                                           first_name=a.first_name,
                                           affiliation=item.entry_row.affiliation(competition),
                                           birth_date=a.birth_date if a.birth_year else None))
        result.append(evt)
    return result


def planned_heats(competition: Competition, have: set) -> list[EvtHeat]:
    """Виды и круги программы, для которых старт ещё не сформирован: пустая строка забега (без спортсменов), чтобы
    в FinishLynx и FieldLynx сразу была вся программа с номерами, кругами и временем. Круги после первого берутся
    из программы вида (финал, полуфинал, финалы А и Б)."""
    from datetime import datetime, time

    from .advance import DEST_ROUND

    tz = timezone.get_current_timezone()
    out = []
    for event in competition.events.select_related("discipline", "age_group"):
        if event.joint_with_id:
            continue                  # общий старт: идёт забегом основного вида
        _, name = event_titles(event)
        prefix = FIELD_PREFIX.get(event.discipline.group, "")
        code = event.discipline.lynx_code.rstrip("0123456789")
        first = Heat.Round.HEATS if event.multi_round else Heat.Round.FINAL
        rounds = [(first, 1, event.start_at)]
        for plan in event.round_plan or []:
            if plan.get("dest") not in DEST_ROUND:
                continue
            start = None
            try:
                h, m = map(int, (plan.get("time") or "").split(":"))
                start = datetime.combine(datetime.fromisoformat(plan["day"]).date(), time(h, m), tzinfo=tz)
            except (ValueError, KeyError, TypeError):
                start = None
            rounds.append((DEST_ROUND[plan["dest"]], 2 if plan["dest"] == "finalB" else 1, start))
        for round_no, number, start in rounds:
            if (event.pk, round_no) in have:
                continue
            have.add((event.pk, round_no))
            out.append(EvtHeat(event_number=event.lynx_number or event.id, round=round_no, heat=number, name=name,
                               start=timezone.localtime(start) if start else None, competition_id=competition.id,
                               field_prefix=prefix, field_code=code))
    return out


def competition_evt(competition: Competition, minimal: bool = False, kind: str = "", etiming: bool = False) -> str:
    """minimal: строки забегов в самой короткой форме из описания Lynx («вид, раунд, забег, название»).
    В файл идут все виды программы: со стартом — забеги со спортсменами, без старта — пустая строка вида."""
    number_events(competition)                 # у вида без номера Lynx результаты не к чему будет привязать
    heats = evt_heats(competition)
    have = set(Heat.objects.filter(event__competition=competition).values_list("event_id", "round"))
    heats += planned_heats(competition, have)
    heats.sort(key=lambda h: (h.start is None, h.start or timezone.now(), h.event_number, h.round, h.heat))
    if kind == "track":                                    # беговые виды: на компьютер FinishLynx
        heats = [h for h in heats if not h.field_prefix]
    elif kind == "field":                                  # технические виды: на компьютеры FieldLynx
        heats = [h for h in heats if h.field_prefix]
    elif kind == "verilynx":
        # VeriLynx (видео сектора) это FinishLynx с профилем VeriLynx: строку вида он читает как беговую
        # («вид, круг, поток, название, …»), строку FieldLynx с «#L…» не поймёт. Номера вида, круга и потока те же,
        # что у FieldLynx, номер спортсмена тот же: по ним портал кладёт кадр VeriLynx к попытке.
        # В файл идут только прыжки с заступом: длина, тройной, пятерной (группа jump_h, Дима 15.12.2026).
        jumps = {e.lynx_number or e.id for e in competition.events.filter(discipline__group="jump_h")}
        heats = [replace(h, field_prefix="", field_code="") for h in heats if h.field_prefix and h.event_number in jumps]
    text = render_evt(heats, etiming)
    if not minimal:
        return text
    out = []
    for line in text.split("\n"):
        if line.startswith(","):
            out.append(line)                      # строки спортсменов как есть
        else:
            out.append(line if FIELD_CODE.match(line.split(",")[4]) else ",".join(line.split(",")[:4]))
    return "\n".join(out)
