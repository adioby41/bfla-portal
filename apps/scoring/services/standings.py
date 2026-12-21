"""Командный зачёт соревнования из результатов в базе: сборка результатов, настройки, итог по командам."""

from decimal import Decimal

from django.db.models import Prefetch

from apps.competitions.models import Competition
from apps.protocols.models import Heat, HeatEntry
from apps.protocols.services import results as rules

from .team import Result, Scoring, TeamTotal, base_points, rank_index, score
from . import ranks


def scoring_for(competition: Competition) -> Scoring:
    custom = [int(x) for x in competition.scoring_custom.split(",") if x.strip().isdigit()]
    return Scoring(system=competition.scoring_system, custom_points=custom, best_n=competition.scoring_best_n or None,
                   relays=competition.scoring_relays, min_rank=competition.scoring_min_rank,
                   relays_in_best=competition.scoring_relays_in_best)


def teams_of(athlete, competition: Competition) -> list[tuple[str, Decimal]]:
    """Команды, которым идут очки спортсмена: первая с коэффициентом 1, вторая по договору с 0,5."""
    if competition.affiliation_mode == "school" and athlete.school_id:
        return [(athlete.school.name, Decimal(1))]
    teams = [(athlete.region.name, Decimal(1))]
    if athlete.second_region_active(competition.start_date):
        teams.append((athlete.region2.name, Decimal("0.5")))
    return teams


def row_teams(row, competition: Competition) -> list[tuple[str, Decimal]]:
    """Команды, которым идут очки старта: по принадлежности в виде (заявки обеих областей или правка секретаря),
    только области, заявившие спортсмена в команду «к». Первая ×1, вторая всегда ×0,5 (Дима, 10.12.2026)."""
    if competition.school_teams:
        # спартакиада ДЮСШ: очки только школе из списка команд, за которую спортсмен выступает в этом виде
        school = row.school_for(competition)
        team = competition.school_teams_by_school().get(school.pk) if school else None
        return [(team.label, Decimal(1))] if team else []
    if not row.region_id or competition.affiliation_mode == "school":
        return teams_of(row.athlete, competition)
    parts = [(row.region, row.first_part, Decimal(1))]
    if row.region2_id:
        parts.append((row.region2, row.second_part, Decimal("0.5")))
    return [(region.name, coef) for region, part, coef in parts if part == "k"]


def relay_team(item, competition: Competition) -> list[tuple[str, Decimal]]:
    """Эстафета приносит очки команде, заявившей её (область заявки), а не области первого участника."""
    if competition.school_teams:
        return row_teams(item.entry_row, competition)
    org = item.entry_row.entry.organization
    if competition.affiliation_mode != "school" and org.region_id:
        return [(org.region.name, Decimal(1))]
    return teams_of(item.athlete, competition)


def _has_result(heat) -> bool:
    return any(i.result_value is not None or i.status or i.attempts for i in heat.entries.all())


def _entries_qs():
    # области строки заявки и спортсмена одним запросом вместе с записями, а не по запросу на каждую строку
    return HeatEntry.objects.select_related(
        "entry_row__region", "entry_row__region2", "entry_row__entry__organization__region",
        "athlete__region", "athlete__region2", "athlete__school")


def _link_athletes(heats) -> None:
    """Спортсмен строки заявки — тот же, что в записи забега: без отдельного запроса на row.athlete."""
    for h in heats:
        for i in h.entries.all():
            if i.entry_row.athlete_id == i.athlete_id:
                i.entry_row.athlete = i.athlete


def _event_heats(event) -> list[Heat]:
    heats = list(event.heats.prefetch_related(Prefetch("entries", queryset=_entries_qs())))
    _link_athletes(heats)
    return heats


def competition_heats(competition: Competition) -> dict[int, list[Heat]]:
    """Забеги всех видов соревнования с записями: два запроса на всё соревнование вместо шести на каждый вид."""
    heats = list(Heat.objects.filter(event__competition=competition).select_related("event__discipline", "event__age_group")
                 .prefetch_related(Prefetch("entries", queryset=_entries_qs())))
    _link_athletes(heats)
    out: dict[int, list[Heat]] = {}
    for h in heats:
        out.setdefault(h.event_id, []).append(h)
    return out


def _vk(item) -> bool:
    """Вне конкурса: места не получает (см. results_apply.is_out_of_competition)."""
    from apps.protocols.services.results_apply import is_out_of_competition

    return is_out_of_competition(item)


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
        ranked = rules.rank_track([(i.pk, i.result_value if not i.status and not _vk(i) else None) for i in items])
        places = {r.key: r.place for r in ranked}
        for item in items:
            item.place = places.get(item.pk)
    return items


def overall_items(event, heats: list[Heat] | None = None) -> list[HeatEntry]:
    """Итоговый протокол вида: места финала, затем не попавшие в финал по результатам предыдущих кругов
    (WA: сначала выбывшие в полуфинале, затем в забегах; внутри круга по времени, все забеги вместе).
    По этим местам считается и командный зачёт (как в протоколах ЧРБ). Разряд — по лучшему результату вида
    (за забег он тоже присваивается)."""
    if heats is None:
        heats = _event_heats(event)
    items = _overall(event, heats)
    best = {}
    for h in heats:
        for i in h.entries.all():
            if i.rank and (i.entry_row_id not in best or rank_index(i.rank) < rank_index(best[i.entry_row_id])):
                best[i.entry_row_id] = i.rank
    for item in items:
        if not item.status and best.get(item.entry_row_id):
            item.rank = best[item.entry_row_id]
    return items


def _overall(event, heats: list[Heat]) -> list[HeatEntry]:
    items = sorted(_final_items(event, heats), key=lambda i: (i.place is None, i.place or 0))
    final_ids = {h.pk for h in heats if h.round == Heat.Round.FINAL}
    field = event.discipline.group in ("jump_h", "jump_v", "throw")
    if event.discipline.group == "combined" or not any(i.heat_id in final_ids for i in items):
        return items
    seen = {i.entry_row_id for i in items}
    offset = sum(1 for i in items if not _vk(i))               # вне конкурса места не занимают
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
            pairs = rules.rank_track([(i, i.result_value if not i.status and not _vk(i) else None) for i in out])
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
        offset += sum(1 for i in out if not _vk(i))
    return items


def team_places(items: list[HeatEntry]) -> dict[int, int]:
    """Места для очков среди участников «к» (как в протоколах ЧРБ): личники и вне конкурса места не занимают;
    равный результат — одно место, следующий идёт сразу за ним (3, 3, 4); финалист, сошедший или
    дисквалифицированный в финале, занимает место после финалистов (очков не получает), не попавшие в финал — дальше."""
    final = [i for i in items if i.heat.round == Heat.Round.FINAL]
    multi = len(final) < len(items) and any(i.heat.round != Heat.Round.FINAL for i in items)
    order = sorted((i for i in final if i.place and not i.status), key=lambda i: i.place)
    if multi:
        order += [i for i in final if not i.place or i.status]
        order += sorted((i for i in items if i.heat.round != Heat.Round.FINAL and i.place and not i.status),
                        key=lambda i: i.place)
    out, slot, prev = {}, 0, None
    for i in order:
        key = (i.heat.round == Heat.Round.FINAL, i.place) if i.place and not i.status else None
        if key is None or key != prev:
            slot += 1
        prev = key
        if i.place and not i.status:
            out[i.pk] = slot
    return out


def collect_results(competition: Competition, official_only: bool = False,
                    overall: dict | None = None) -> list[tuple[Result, HeatEntry]]:
    """official_only: только виды, результаты которых утвердил секретарь (публичные страницы).
    overall: уже посчитанные итоговые протоколы видов {event_id: overall_items}, чтобы не считать их второй раз."""
    out = []
    heats = None
    for event in competition.events.select_related("discipline", "age_group"):
        if official_only and event.results_official_at is None:
            continue
        group = event.discipline.group
        # места среди участников «к» по итоговому протоколу вида (с не попавшими в финал): личники и вне конкурса
        # места не занимают, равные места делят
        if overall is not None and event.pk in overall:
            full = overall[event.pk]
        else:
            heats = competition_heats(competition) if heats is None else heats
            full = overall_items(event, heats.get(event.pk, []))
        items = [i for i in full if i.entry_row.scoring_part() == "k"]
        if competition.school_teams:
            # спартакиада: «к» школы не из списка команд места не занимает (заявка такую не пропустит, но секретарь
            # мог поставить вручную)
            items = [i for i in items if row_teams(i.entry_row, competition)]
        team_place = team_places(items)
        last = max(team_place.values(), default=0)  # последнее место вида: нужно для штрафов по местам
        d = event.discipline
        relay_ranked = group == "relay" and ranks.event_key(d.code, group, d.distance_m) is not None
        for item in items:
            result = Result(athlete_id=item.athlete_id, event_id=event.pk, relay=group == "relay", relay_ranked=relay_ranked,
                            combined=group == "combined",
                            place=team_place.get(item.pk), participation="k", rank=item.rank,
                            status=item.status, event_last=last,
                            record=item.record, voided=bool(item.void_reason),
                            teams=relay_team(item, competition) if group == "relay" else row_teams(item.entry_row, competition))
            out.append((result, item))
    return out


def standings(competition: Competition, official_only: bool = False) -> tuple[list[TeamTotal], dict[int, HeatEntry]]:
    pairs = collect_results(competition, official_only)
    totals = score([r for r, _ in pairs], scoring_for(competition))
    return totals, {id(r): item for r, item in pairs}


def team_groups(competition: Competition, totals: list[TeamTotal]):
    """Спартакиада ДЮСШ: итог отдельно среди городских и районных школ. Иначе одна таблица (None)."""
    if not competition.school_teams:
        return None
    from .team import split_groups

    group_of = {t.label: t.category for t in competition.school_teams_by_school().values()}
    titles = [("city", "Командные результаты среди городских ДЮСШ"),
              ("district", "Командные результаты среди районных ДЮСШ")]
    groups = split_groups(totals, group_of, titles, scoring_for(competition))
    present = {c for c in group_of.values()}
    return [(title, items) for (code, _), (title, items) in zip(titles, groups) if code in present]


def scored_rows(total: TeamTotal, items: dict[int, HeatEntry], competition: Competition):
    """Строки разбивки команды: спортсмен, вид, место, разряд, очки."""
    rows = []
    for s in total.counted:
        item = items[id(s.result)]
        rows.append({"athlete": item.athlete, "event": item.heat.event, "place": item.place, "rank": s.result.rank,
                     "points": s.points, "record": s.result.record, "result": item.result})
    return rows


def points_by_item(competition: Competition) -> dict[int, Decimal]:
    """Очки, которые принёс результат команде: по таблице или местам, с коэффициентом разряда и бонусом за рекорд.
    Только участники «к»; результаты, места по которым ещё не определены, очков не дают."""
    scoring = scoring_for(competition)
    out: dict[int, Decimal | list[Decimal]] = {}
    for result, item in collect_results(competition):
        points = base_points(result, scoring)
        # две области или только вторая: очки каждой области, как в протоколах ЧРБ «4-2»
        shares = [points * coef for _, coef in result.teams]
        out[item.pk] = shares if points and (len(shares) > 1 or shares and shares[0] != points) else points
    return out


def team_matrix(competition: Competition, official_only: bool = True, overall: dict | None = None) -> dict:
    """Командные результаты как в судейском Excel ЧРБ: строки — команды, колонки — виды (м/ж), в клетке очки каждого
    зачётного результата команды в виде; затем всего, количество зачётов и место."""
    from apps.protocols.services.result_doc import event_order_key

    pairs = collect_results(competition, official_only, overall)
    totals = score([r for r, _ in pairs], scoring_for(competition))
    events = {item.heat.event_id: item.heat.event for _, item in pairs}
    used = {s.result.event_id for t in totals for s in t.counted}
    columns = sorted((e for pk, e in events.items() if pk in used), key=event_order_key)
    rows = []
    for t in totals:
        if not t.team:
            continue
        cells = {}
        for s in t.counted:
            cells.setdefault(s.result.event_id, []).append(s.points)
        rows.append({"team": t.team, "place": t.rank, "total": t.total, "count": len(t.counted),
                     "cells": [sorted(cells.get(e.pk, []), reverse=True) for e in columns]})
    rows.sort(key=lambda r: r["team"])        # как в Excel: по алфавиту, место — в последней колонке
    return {"columns": columns, "rows": rows}
