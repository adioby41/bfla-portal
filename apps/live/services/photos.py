"""Снимки вида для страниц «Результаты» и страницы вида: фотофиниш забегов и кадры заступов.

Снимки лежат у онлайн-данных Lynx (LiveRun.photo, LiveAttempt.photo) и связаны с видом через его номер Lynx."""

from __future__ import annotations

from apps.lynx.models import LiveAttempt, LiveRun
from apps.lynx.services import ingest, marks
from apps.protocols.models import Heat
from apps.protocols.services.naming import event_titles


def _heat_labels(events) -> dict:
    """(вид, круг, номер забега) → подпись «Финал, забег 2» / «Забег 2»."""
    out = {}
    for h in Heat.objects.filter(event__in=events).select_related("event"):
        out[(h.event_id, h.round, h.number)] = h.label or f"Забег {h.number}"
    return out


def _add_manual(out: dict, heat) -> None:
    label = heat.label or f"Забег {heat.number}"
    out.setdefault(heat.event_id, {"finish": [], "fouls": []})["finish"].append(
        {"label": label, "url": heat.photo.url, "title": label})


def _manual_only(manual) -> dict:
    out: dict = {}
    for h in manual:
        _add_manual(out, h)
    return out


def competition_photos(competition, events=None) -> dict:
    """{id вида: {"finish": [{"label", "url"}], "fouls": [{"name", "team", "bib", "attempt", "url"}]}}.
    Снимки Lynx — у видов с номером Lynx; фотофиниш, загруженный секретарём на забег вручную, — у любого вида."""
    events = list(events if events is not None else competition.events.select_related("discipline"))
    by_no = {e.lynx_number: e for e in events if e.lynx_number}
    manual = list(Heat.objects.filter(event__in=events).exclude(photo="").select_related("event__discipline").order_by("event", "round", "number"))
    if not by_no:
        return _manual_only(manual)
    runs = list(LiveRun.objects.filter(competition=competition, event_no__in=by_no).exclude(photo="")
                .order_by("event_no", "round", "heat"))
    fouls = list(LiveAttempt.objects.filter(competition=competition, event_no__in=by_no, kind__iexact="X").exclude(photo="")
                 .order_by("event_no", "round", "bib", "attempt"))
    if not runs and not fouls:                              # снимков Lynx нет: лишних запросов не делаем
        return _manual_only(manual)
    labels = _heat_labels(by_no.values())
    bibs = marks.bib_athletes(competition)
    titles = {e.pk: event_titles(e)[0] for e in by_no.values()}
    rounds: dict = {}
    for key in labels:
        rounds.setdefault((key[0], key[2]), []).append(key[1])
    out: dict = {}
    covered = set()
    for run in runs:
        event = by_no[run.event_no]
        if event.discipline.group in ("jump_h", "jump_v", "throw"):
            continue
        rnd = run.round
        if (event.pk, rnd, run.heat) not in labels and len(rounds.get((event.pk, run.heat), [])) == 1:
            rnd = rounds[(event.pk, run.heat)][0]          # у вида один круг: номер круга из Lynx не важен
        label = labels.get((event.pk, rnd, run.heat)) or f"Забег {run.heat}"
        covered.add((event.pk, rnd, run.heat))
        out.setdefault(event.pk, {"finish": [], "fouls": []})["finish"].append(
            {"label": label, "url": run.photo.url, "title": f"{titles[event.pk]}, {label.lower()}"})
    for h in manual:                                        # вручную — только где снимка Lynx нет
        if (h.event_id, h.round, h.number) not in covered:
            _add_manual(out, h)
    from apps.athletes.models import Athlete

    people = Athlete.objects.in_bulk([bibs[a.bib] for a in fouls if a.bib in bibs])
    for a in fouls:
        event = by_no[a.event_no]
        person = people.get(bibs.get(a.bib))
        if person is not None:                              # в Lynx имя бывает латиницей или «Имя Фамилия»
            a.name = f"{person.last_name} {person.first_name}"
        out.setdefault(event.pk, {"finish": [], "fouls": []})["fouls"].append(
            {"name": a.name, "team": a.team, "bib": a.bib, "attempt": a.attempt, "url": a.photo.url,
             "event": titles[event.pk]})
    return out
