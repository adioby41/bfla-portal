"""Командный зачёт соревнования из результатов в базе: сборка результатов, настройки, итог по командам."""

from decimal import Decimal

from apps.competitions.models import Competition
from apps.protocols.models import Heat, HeatEntry
from apps.protocols.services import results as rules

from .team import Result, Scoring, TeamTotal, base_points, score


def scoring_for(competition: Competition) -> Scoring:
    custom = [int(x) for x in competition.scoring_custom.split(",") if x.strip().isdigit()]
    return Scoring(system=competition.scoring_system, custom_points=custom, best_n=competition.scoring_best_n or None,
                   relays=competition.scoring_relays, min_rank=competition.scoring_min_rank)


def teams_of(athlete, competition: Competition) -> list[tuple[str, Decimal]]:
    """Команды, которым идут очки спортсмена: первая с коэффициентом 1, вторая по договору с 0,5."""
    if competition.affiliation_mode == "school" and athlete.school_id:
        return [(athlete.school.name, Decimal(1))]
    teams = [(athlete.region.name, Decimal(1))]
    if athlete.second_region_active(competition.start_date):
        teams.append((athlete.region2.name, Decimal("0.5")))
    return teams


def _has_result(heat) -> bool:
    return any(i.result_value is not None or i.status or i.attempts for i in heat.entries.all())


def _event_heats(event) -> list[Heat]:
    return list(event.heats.prefetch_related("entries__entry_row", "entries__athlete__region",
                                             "entries__athlete__region2", "entries__athlete__school"))


def _final_items(event, heats: list[Heat] | None = None) -> list[HeatEntry]:
    """Записи, по которым определены места вида: финал, если в нём уже есть результаты, иначе последний круг с
    результатами (забеги вместе по времени)."""
    if heats is None:
        heats = _event_heats(event)
    finals = [h for h in heats if h.round == Heat.Round.FINAL]
    use_final = bool(finals) and (any(_has_result(h) for h in finals) or not any(_has_result(h) for h in heats))
    if use_final:
        used = finals
    else:
        with_results = sorted({h.round for h in heats if _has_result(h)})
        used = [h for h in heats if h.round == with_results[-1]] if with_results else heats
    items = [i for h in used for i in h.entries.all()]
    if not use_final and len(used) > 1 and event.discipline.group not in ("jump_h", "jump_v", "throw"):
        # круг из нескольких забегов без финала: общий зачёт по времени
        ranked = rules.rank_track([(i.pk, i.result_value if not i.status else None) for i in items])
        places = {r.key: r.place for r in ranked}
        for item in items:
            item.place = places.get(item.pk)
    return items


def overall_items(event) -> list[HeatEntry]:
    """Итоговый протокол вида: места финала, затем не попавшие в финал по результатам предыдущих кругов
    (WA: сначала выбывшие в полуфинале, затем в забегах; внутри круга по времени, все забеги вместе).
    Для командного зачёта не используется: очки идут только по местам финала."""
    heats = _event_heats(event)
    items = sorted(_final_items(event, heats), key=lambda i: (i.place is None, i.place or 0))
    final_ids = {h.pk for h in heats if h.round == Heat.Round.FINAL}
    field = event.discipline.group in ("jump_h", "jump_v", "throw")
    if event.discipline.group == "combined" or not any(i.heat_id in final_ids for i in items):
        return items
    seen = {i.entry_row_id for i in items}
    offset = len(items)
    for rnd in sorted({h.round for h in heats if h.round != Heat.Round.FINAL}, reverse=True):
        out = [i for h in heats if h.round == rnd for i in h.entries.all() if i.entry_row_id not in seen]
        if field:
            # в технике место квалификации уже общее по всем группам (с переигровкой равенства по попыткам)
            ranked = sorted(out, key=lambda i: (i.place is None, i.place or 0))
            prev_place, prev_new = None, None
            for n, item in enumerate(ranked, 1):
                if item.place is None:
                    continue
                new_place = prev_new if item.place == prev_place else offset + n
                prev_place, prev_new, item.place = item.place, new_place, new_place
        else:
            pairs = rules.rank_track([(i, i.result_value if not i.status else None) for i in out])
            ranked, previous = [], None
            for r in pairs:
                item = r.key
                if r.place is None:
                    item.place = None
                elif previous is not None and r.value == previous.value:
                    item.place = previous.key.place  # одинаковое время до тысячных: одно место
                else:
                    item.place = offset + r.place
                previous = r
                ranked.append(item)
        items += ranked
        seen |= {i.entry_row_id for i in out}
        offset += len(out)
    return items


def collect_results(competition: Competition, official_only: bool = False) -> list[tuple[Result, HeatEntry]]:
    """official_only: только виды, результаты которых утвердил секретарь (публичные страницы)."""
    out = []
    for event in competition.events.select_related("discipline", "age_group"):
        if official_only and event.results_official_at is None:
            continue
        group = event.discipline.group
        items = _final_items(event)
        last = max((i.place or 0 for i in items), default=0)  # последнее место вида: нужно для штрафов по местам
        for item in items:
            if item.entry_row.participation != "k":
                continue
            result = Result(athlete_id=item.athlete_id, event_id=event.pk, relay=group == "relay",
                            combined=group == "combined",
                            place=None if item.status else item.place, participation="k", rank=item.rank,
                            status=item.status, event_last=last,
                            record=item.record, voided=bool(item.void_reason),
                            teams=teams_of(item.athlete, competition))
            out.append((result, item))
    return out


def standings(competition: Competition, official_only: bool = False) -> tuple[list[TeamTotal], dict[int, HeatEntry]]:
    pairs = collect_results(competition, official_only)
    totals = score([r for r, _ in pairs], scoring_for(competition))
    return totals, {id(r): item for r, item in pairs}


def scored_rows(total: TeamTotal, items: dict[int, HeatEntry], competition: Competition):
    """Строки разбивки команды: спортсмен, вид, место, разряд, очки."""
    rows = []
    for s in total.counted:
        item = items[id(s.result)]
        rows.append({"athlete": item.athlete, "event": item.heat.event, "place": s.result.place, "rank": s.result.rank,
                     "points": s.points, "record": s.result.record, "result": item.result})
    return rows


def points_by_item(competition: Competition) -> dict[int, Decimal]:
    """Очки, которые принёс результат команде: по таблице или местам, с коэффициентом разряда и бонусом за рекорд.
    Только участники «к»; результаты, места по которым ещё не определены, очков не дают."""
    scoring = scoring_for(competition)
    out: dict[int, Decimal] = {}
    for result, item in collect_results(competition):
        out[item.pk] = base_points(result, scoring)
    return out
