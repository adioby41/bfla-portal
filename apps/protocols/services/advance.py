"""Переход в следующий круг: кто проходит из забегов (по месту и по времени) и из квалификации (по лучшим результатам).
Правила World Athletics TR 20: в следующий круг идут первые N каждого забега по месту и ещё q лучших по результату
из остальных; дорожки в новом круге по жребию группами TR 20.4 по результатам прошлого круга."""

from __future__ import annotations

import random
from datetime import timedelta
from decimal import Decimal

from django.db import transaction

from apps.competitions.models import CompetitionEvent

from ..models import Heat, HeatEntry
from apps.competitions.services import rounds as rounds_schedule

from .seeding import Starter, plan_event

TECH = ("jump_h", "jump_v", "throw")
FINAL_SIZE_FIELD = 12


def default_advance(heat_count: int, lanes: int | None) -> tuple[int, int]:
    """Предложение по умолчанию: заполнить следующий круг до числа дорожек: N по месту и q по времени."""
    target = lanes or 8
    by_place = max(1, target // max(heat_count, 1))
    return by_place, max(0, target - by_place * heat_count)


def take_with_ties(ranked: list[dict], count: int) -> list[dict]:
    """Первые count по результату; при равенстве на последнем проходном месте проходят все равные (WA TR 21.3).
    Результат сравнивается с тысячными, как его отдаёт FinishLynx."""
    chosen = ranked[:count]
    if chosen:
        last = chosen[-1]["value"]
        chosen += [r for r in ranked[count:] if r["value"] == last]
    return chosen


def pick_qualifiers(rows: list[dict], by_place: int, by_time: int, lower_is_better: bool) -> list[dict]:
    """rows: {heat, place, value, status, key}. Проходят первые by_place каждого забега и by_time лучших из остальных.
    Спортсмены со статусом (DNS, DNF, DQ, NM) и без результата не проходят."""
    ok = [r for r in rows if not r["status"] and r["value"] is not None]
    chosen = [r for r in ok if r["place"] is not None and r["place"] <= by_place]
    rest = [r for r in ok if r not in chosen]
    rest.sort(key=lambda r: r["value"], reverse=not lower_is_better)
    return _mark(chosen, "Q") + _mark(take_with_ties(rest, by_time), "q")


def _mark(rows: list[dict], how: str) -> list[dict]:
    for r in rows:
        r["qual"] = how
    return rows


def seeding_order(chosen: list[dict], lower_is_better: bool) -> list[dict]:
    """Посев прошедших в следующий круг (TR 20.4.3): сначала прошедшие по месту, по занятому месту, при равном
    месте по результату; затем прошедшие по времени, по результату. Победитель тактического забега получает
    центральную дорожку раньше быстрого, но четвёртого в своём забеге."""
    def value(r):
        return r["value"] if lower_is_better else -r["value"]
    by_place = sorted((r for r in chosen if r.get("qual") == "Q"), key=lambda r: (r["place"], value(r)))
    by_time = sorted((r for r in chosen if r.get("qual") != "Q"), key=value)
    return by_place + by_time


def _starters(chosen: list[dict], lower_is_better: bool, track: bool) -> tuple[list[Starter], bool]:
    """Участники следующего круга и как их сравнивать. В беге посев по месту и времени: в seed идёт номер в посеве."""
    if not track:
        return [Starter(key=r["item"].entry_row_id, seed=r["value"], athlete_id=r["item"].athlete_id)
                for r in chosen], lower_is_better
    ordered = seeding_order(chosen, lower_is_better)
    return [Starter(key=r["item"].entry_row_id, seed=Decimal(n), athlete_id=r["item"].athlete_id)
            for n, r in enumerate(ordered, start=1)], True


def pick_best(rows: list[dict], count: int, lower_is_better: bool) -> list[dict]:
    """Из квалификации: count лучших по результату."""
    ok = [r for r in rows if not r["status"] and r["value"] is not None]
    ok.sort(key=lambda r: r["value"], reverse=not lower_is_better)
    return ok[:count]


def pick_final_tech(rows: list[dict], standard: str, count: int, lower_is_better: bool) -> list[dict]:
    """Финал в технических видах: выполнившие квалификационный норматив проходят все, а если их меньше нужного числа,
    остальных добирают по лучшим результатам до количества человек в финале."""
    ok = [r for r in rows if not r["status"] and r["value"] is not None]
    ok.sort(key=lambda r: r["value"], reverse=not lower_is_better)
    try:
        limit = Decimal(str(standard).replace(",", ".")) if standard else None
    except ArithmeticError:
        limit = None
    chosen = [r for r in ok if limit is not None and (r["value"] <= limit if lower_is_better else r["value"] >= limit)]
    for r in ok:
        if len(chosen) >= (count or 0):
            break
        if r not in chosen:
            chosen.append(r)
    return chosen


def last_round(event: CompetitionEvent) -> int | None:
    rounds = list(event.heats.values_list("round", flat=True))
    return max(rounds) if rounds else None


def next_round_options(event: CompetitionEvent) -> list[tuple[int, str]]:
    """Какие круги можно создать после последнего."""
    last = last_round(event)
    if last is None or last == Heat.Round.FINAL:
        return []
    if event.discipline.group in TECH:
        return [(Heat.Round.FINAL, "Финал")]
    if last == Heat.Round.HEATS:
        return [(Heat.Round.SEMI, "Полуфинал"), (Heat.Round.FINAL, "Финал")]
    return [(Heat.Round.FINAL, "Финал")]


@transaction.atomic
def build_next_round(event: CompetitionEvent, to_round: int, *, by_place: int, by_time: int,
                     rng: random.Random | None = None) -> int:
    """Создаёт следующий круг из результатов последнего. Возвращает число прошедших."""
    from .start_lists import default_lanes, default_per_heat

    rng = rng or random.Random()
    last = last_round(event)
    if last is None or to_round <= last:
        raise ValueError("круг уже сформирован")
    discipline = event.discipline
    lower = discipline.lower_is_better
    items = list(HeatEntry.objects.filter(heat__event=event, heat__round=last).select_related("entry_row", "heat"))
    rows = [{"item": i, "heat": i.heat_id, "place": i.place, "value": i.result_value, "status": i.status} for i in items]
    if discipline.group in TECH:
        chosen = pick_best(rows, by_place, lower)
    else:
        chosen = pick_qualifiers(rows, by_place, by_time, lower)
    if not chosen:
        return 0
    lanes = event.lanes or default_lanes(event)
    per_heat = event.per_heat or default_per_heat(event)
    starters, seed_lower = _starters(chosen, lower, discipline.group not in TECH)
    by_row = {r["item"].entry_row_id: r["item"] for r in chosen}
    plans = plan_event(starters, lower_is_better=seed_lower, lanes=lanes, per_heat=per_heat, rng=rng)
    if to_round == Heat.Round.FINAL and len(plans) > 1:
        raise ValueError("в финале больше одного забега: уменьшите число прошедших")
    event.multi_round = True
    event.save(update_fields=["multi_round"])
    previous = max((h.start_at for h in event.heats.all() if h.start_at), default=None)
    base = previous + timedelta(hours=1) if previous else None          # время секретарь поправит
    for plan in plans:
        start_at = base + timedelta(minutes=event.heat_interval * (plan.number - 1)) if base else None
        heat = Heat.objects.create(event=event, round=to_round, number=plan.number, start_at=start_at)
        HeatEntry.objects.bulk_create([
            HeatEntry(heat=heat, entry_row_id=key, athlete_id=by_row[key].athlete_id, position=position)
            for key, position in plan.positions.items()])
    return len(chosen)


DEST = {"semi": "Полуфинал", "final": "Финал", "finalA": "Финал А", "finalB": "Финал Б"}
DEST_ROUND = {"semi": Heat.Round.SEMI, "final": Heat.Round.FINAL, "finalA": Heat.Round.FINAL, "finalB": Heat.Round.FINAL}
DEST_NAME = {"finalA": "Финал А", "finalB": "Финал Б"}


def rules(event) -> list[dict]:
    """Правила выхода вида: [{"dest": "finalA", "place": 2, "time": 2}, ...]. place: первые N каждого забега по месту,
    time: ещё столько лучших по времени из оставшихся. Порядок строк это порядок заполнения: сначала финал А."""
    out = []
    for r in event.advance_rules or []:
        dest = r.get("dest")
        place, time = int(r.get("place") or 0), int(r.get("time") or 0)
        if dest in DEST and (place or time):
            out.append({"dest": dest, "place": place, "time": time, "start": str(r.get("start") or ""), "day": str(r.get("day") or ""),
                        "standard": str(r.get("standard") or "")})
    for tier in out:                                    # день и время круга из программы
        planned = next((p for p in (event.round_plan or []) if p.get("dest") == tier["dest"]), None)
        if planned:
            tier["start"], tier["day"] = planned.get("time", "") or tier["start"], planned.get("day", "") or tier["day"]
    if not out and event.advance_place:                 # прежнее правило из двух чисел
        out.append({"dest": "final", "place": event.advance_place, "time": event.advance_time or 0, "start": "", "day": "", "standard": ""})
    return out


def tier_text(event, tier: dict, offset: int | None = None) -> str:
    """Строка правила для протокола. offset: сколько человек уже заняли предыдущие финалы (для «5-8 место»)."""
    place, time = tier["place"], tier["time"]
    if event.discipline.group in TECH:
        count = place or time
        standard = tier.get("standard", "")
        if standard and count:
            return f"{DEST[tier['dest']]}: выполнившие норматив {standard} м, добор лучших до {count} человек"
        if standard:
            return f"{DEST[tier['dest']]}: выполнившие норматив {standard} м"
        return f"{DEST[tier['dest']]}: {count} лучших по результату"
    mark = {"finalA": "qА", "finalB": "qБ"}.get(tier["dest"], "q")
    parts = []
    if place:
        parts.append(f"первые {place} из каждого забега (Q)")
    if time:
        if not place and tier["dest"] == "finalB" and offset is not None:
            span = f"{offset + 1}" if time == 1 else f"{offset + 1}-{offset + time}"
            parts.append(f"{span} место по времени ({mark})")
        else:
            parts.append((f"{time} лучших" if not place else f"и {time} лучших") + f" по времени ({mark})")
    return f"{DEST[tier['dest']]}: " + " ".join(parts)


def advance_lines(event) -> list[str]:
    """Строки правил для стартового протокола первого круга; вид с одним кругом их не печатает."""
    if not event.multi_round:
        return []
    first = min((h.round for h in event.heats.all()), default=None)
    if first is None or first == Heat.Round.FINAL:
        return []
    heat_count = len([h for h in event.heats.all() if h.round == first])
    lines, taken = [], {}
    for t in rules(event):
        round_number = DEST_ROUND[t["dest"]]
        lines.append(tier_text(event, t, taken.get(round_number)))
        if taken.get(round_number, 0) is not None and heat_count:
            taken[round_number] = taken.get(round_number, 0) + t["place"] * heat_count + t["time"]
        else:
            taken[round_number] = None if t["place"] else taken.get(round_number, 0) + t["time"]
    return lines


def qualify(rows: list[dict], tiers: list[dict], lower_is_better: bool) -> list[tuple[dict, list[dict]]]:
    """Кто куда проходит: по строкам правил по очереди, уже прошедшие в другой финал не берутся."""
    ok = [r for r in rows if not r["status"] and r["value"] is not None]
    taken: set[int] = set()
    out = []
    for tier in tiers:
        free = [r for r in ok if id(r) not in taken]
        by_place = [r for r in free if tier["place"] and r["place"] is not None and r["place"] <= tier["place"]]
        rest = [r for r in free if r not in by_place]
        rest.sort(key=lambda r: r["value"], reverse=not lower_is_better)
        chosen = _mark(by_place, "Q") + _mark(take_with_ties(rest, tier["time"]), "q")
        taken |= {id(r) for r in chosen}
        out.append((tier, chosen))
    return out


def plan_from_rules(event: CompetitionEvent, rng: random.Random | None = None,
                    tied: list[int] | None = None) -> list[dict]:
    """Следующий круг по правилам вида без записи в базу: [{round, number, name, start_at, positions {строка: дорожка},
    athletes {строка: спортсмен}, qual {строка: Q/q}}]. Ошибки правил и равенства как ValueError.
    tied: список, куда сложить строки равных на последнем проходном месте, если всем не хватает дорожек; тогда
    вместо ошибки они в круг не ставятся (кого взять, решает жребий секретаря)."""
    from .start_lists import default_lanes, default_per_heat

    rng = rng or random.Random()
    tiers = rules(event)
    last = last_round(event)
    if not tiers or last is None:
        raise ValueError("правила выхода не заданы")
    ahead = [DEST_ROUND[t["dest"]] for t in tiers if DEST_ROUND[t["dest"]] > last]
    if not ahead:
        raise ValueError("для следующего круга нет правил выхода")
    tiers = [t for t in tiers if DEST_ROUND[t["dest"]] == min(ahead)]       # переход в ближайший круг
    discipline = event.discipline
    lower = discipline.lower_is_better
    items = list(HeatEntry.objects.filter(heat__event=event, heat__round=last).select_related("entry_row", "heat"))
    rows = [{"item": i, "heat": i.heat_id, "place": i.place, "value": i.result_value, "status": i.status} for i in items]
    if discipline.group in TECH:
        picked = []
        taken: set[int] = set()
        for tier in tiers:
            free = [r for r in rows if id(r) not in taken]
            chosen = pick_final_tech(free, tier.get("standard", ""), tier["place"] or tier["time"], lower)
            _mark(chosen, "q")
            taken |= {id(r) for r in chosen}
            picked.append((tier, chosen))
    else:
        picked = qualify(rows, tiers, lower)
    lanes = event.lanes or default_lanes(event)
    per_heat = event.per_heat or default_per_heat(event)
    previous = max((h.start_at for h in event.heats.all() if h.start_at), default=None)
    base = previous + timedelta(hours=1) if previous else None
    number_in_round: dict[int, int] = {}
    out = []
    for tier, chosen in picked:
        if not chosen:
            continue
        to_round = DEST_ROUND[tier["dest"]]
        if to_round <= last:
            raise ValueError("этот круг уже сформирован")
        starters, seed_lower = _starters(chosen, lower, discipline.group not in TECH)
        plans = plan_event(starters, lower_is_better=seed_lower, lanes=lanes, per_heat=per_heat, rng=rng)
        if to_round == Heat.Round.FINAL and len(plans) > 1:
            tie = tier["time"] and len(chosen) > tier["time"] + sum(1 for r in chosen if r["place"] is not None
                                                                   and tier["place"] and r["place"] <= tier["place"])
            if tie and tied is not None:
                by_time = [r for r in chosen if r.get("qual") != "Q"]
                boundary = by_time[-1]["value"] if by_time else None
                group = [r for r in by_time if r["value"] == boundary]
                tied.extend(r["item"].entry_row_id for r in group)
                chosen = [r for r in chosen if r not in group]
                starters, seed_lower = _starters(chosen, lower, discipline.group not in TECH)
                plans = plan_event(starters, lower_is_better=seed_lower, lanes=lanes, per_heat=per_heat, rng=rng)
        by_row = {r["item"].entry_row_id: r for r in chosen}
        if to_round == Heat.Round.FINAL and len(plans) > 1:
            if tie:
                raise ValueError(f"в «{DEST[tier['dest']]}» равенство на последнем месте по времени, всем не хватает "
                                 "дорожек: по правилам нужен жребий, выберите прошедших вручную")
            raise ValueError(f"в «{DEST[tier['dest']]}» больше одного забега: уменьшите число прошедших")
        for plan in plans:
            number = number_in_round.get(to_round, 0) + 1
            number_in_round[to_round] = number
            planned = rounds_schedule.parse_start(event, tier.get("start", ""), tier.get("day", ""))
            first_start = planned or base
            start_at = first_start + timedelta(minutes=event.heat_interval * (number - 1)) if first_start else None
            out.append({"round": to_round, "number": number, "name": DEST_NAME.get(tier["dest"], ""),
                        "start_at": start_at, "positions": dict(plan.positions),
                        "athletes": {key: by_row[key]["item"].athlete_id for key in plan.positions},
                        "qual": {key: by_row[key].get("qual", "") for key in plan.positions}})
    return out


def write_round(event: CompetitionEvent, heats: list[dict]) -> int:
    """Записывает круг: heats как у plan_from_rules (qual не нужен). Возвращает число участников."""
    total = 0
    for h in heats:
        heat = Heat.objects.create(event=event, round=h["round"], number=h["number"], start_at=h["start_at"],
                                   name=h.get("name", ""))
        HeatEntry.objects.bulk_create([
            HeatEntry(heat=heat, entry_row_id=key, athlete_id=h["athletes"][key], position=position)
            for key, position in h["positions"].items()])
        total += len(h["positions"])
    event.multi_round = True
    event.save(update_fields=["multi_round"])
    return total


@transaction.atomic
def build_from_rules(event: CompetitionEvent, rng: random.Random | None = None) -> int:
    """Создаёт следующие круги по правилам вида: полуфинал, финал или финалы А и Б. Возвращает число прошедших."""
    heats = plan_from_rules(event, rng)
    if not heats:
        event.multi_round = True
        event.save(update_fields=["multi_round"])
        return 0
    return write_round(event, heats)


def first_round_name(event) -> str:
    """Название круга в заголовке стартового протокола, только у видов с несколькими кругами."""
    if not event.multi_round:
        return ""
    first = min((h.round for h in event.heats.all()), default=None)
    if first is None:
        return ""
    if event.discipline.group in TECH:
        return "Квалификация" if first != Heat.Round.FINAL else "Финал"
    return {Heat.Round.HEATS: "Предварительные забеги", Heat.Round.SEMI: "Полуфинал", Heat.Round.FINAL: "Финал"}[first]


def round_name(event, round_number: int) -> str:
    """Название круга в заголовке стартового протокола этого круга."""
    if event.discipline.group in TECH:
        return "Квалификация" if round_number != Heat.Round.FINAL else "Финал"
    return {Heat.Round.HEATS: "Предварительные забеги", Heat.Round.SEMI: "Полуфинал",
            Heat.Round.FINAL: "Финал"}.get(round_number, "")


def planned_without_rules(event) -> list[str]:
    """Круги, запланированные в программе, для которых не заданы правила выхода: старт этих кругов не формируется."""
    have = {t["dest"] for t in rules(event)}
    return [DEST[p["dest"]] for p in (event.round_plan or []) if p.get("dest") in DEST and p["dest"] not in have]


def later_rounds(event) -> list[int]:
    """Круги после первого, уже сформированные в виде."""
    rounds = sorted(set(event.heats.values_list("round", flat=True)))
    return rounds[1:]


def drop_last_round(event) -> str | None:
    """Удаляет последний сформированный круг, если в нём ещё нет результатов: после правки результатов
    прошлого круга его можно сформировать заново. Утверждение вида снимается. Возвращает ошибку или None."""
    later = later_rounds(event)
    if not later:
        return "Следующий круг ещё не сформирован"
    last = later[-1]
    items = HeatEntry.objects.filter(heat__event=event, heat__round=last)
    if any(i.result_value is not None or i.status or i.attempts for i in items):
        return "В последнем круге уже есть результаты: удалить его нельзя"
    event.heats.filter(round=last).delete()
    event.results_official_at = None
    event.official_round = None
    event.save(update_fields=["results_official_at", "official_round"])
    from apps.athletes.services import portal_results

    portal_results.sync_event_safely(event)              # утверждение снято: из карточек тоже
    from apps.protocols.services import published as _published
    _published.schedule(event.competition_id)          # итоговый PDF собирается в фоне
    return None


def after_confirm(event) -> str:
    """После утверждения круга формирует следующий по правилам выхода, если они заданы. Возвращает текст для секретаря."""
    last = last_round(event)
    missing = planned_without_rules(event)
    if missing and (last or 0) < Heat.Round.FINAL:
        return ("Правила выхода не заданы для: " + ", ".join(missing) +
                ". Откройте страницу вида и заполните их, тогда стартовый список сформируется.")
    if not event.multi_round or last is None or last >= Heat.Round.FINAL or not rules(event):
        return ""
    try:
        count = build_from_rules(event)
    except ValueError as error:
        return f"Следующий круг не сформирован: {error}."
    if not count:
        return "Следующий круг не сформирован: нет прошедших, проверьте результаты."
    names = ", ".join(sorted({h.label for h in event.heats.filter(round__gt=last)}))
    return f"Следующий круг сформирован по правилам выхода ({names}): прошли {count}. Стартовый протокол и lynx.evt обновлены."


def setup_problems(event) -> list[str]:
    """Что не настроено у вида: без этого стартовый список не формируется (в списке видов у вида стоит «!»)."""
    out = []
    if event.discipline.group == "jump_v" and not (event.bar_heights or "").strip():
        out.append("не задан подъём высот")
    if event.multi_round:
        missing = planned_without_rules(event)
        if missing:
            out.append("не заданы правила выхода: " + ", ".join(missing))
        elif not rules(event):
            out.append("не настроен выход в следующий круг")
    return out
