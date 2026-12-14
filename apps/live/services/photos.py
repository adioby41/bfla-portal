"""Снимки вида для страниц «Результаты» и страницы вида: фотофиниш забегов и кадры заступов.

Снимки лежат у онлайн-данных Lynx (LiveRun.photo, LiveAttempt.photo) и связаны с видом через его номер Lynx."""

from __future__ import annotations

from apps.lynx.models import LiveAttempt, LiveRun
from apps.lynx.services import ingest, marks
from apps.protocols.models import Heat
from apps.protocols.services.naming import event_titles


def top3(run, bibs=None) -> list[dict]:
    """Первые трое забега для наложения на фотофиниш: место, имя, команда, время как в протоколе, реакция."""
    from .board import _time_text

    shown = ingest.run_display(run, bibs)
    return [{"place": r["place"], "name": r["name"], "team": r["team"], "time": _time_text(r["time"], run.event),
             "reaction": r.get("reaction") or ""} for r in shown["top3"]]


def _heat_labels(events) -> dict:
    """(вид, круг, номер забега) → подпись «Финал, забег 2» / «Забег 2»."""
    out = {}
    for h in Heat.objects.filter(event__in=events).select_related("event"):
        out[(h.event_id, h.round, h.number)] = h.label or f"Забег {h.number}"
    return out


def competition_photos(competition, events=None) -> dict:
    """{id вида: {"finish": [{"label", "url"}], "fouls": [{"name", "team", "bib", "attempt", "url"}]}}.
    Только виды с номером Lynx и только снимки, которые есть."""
    events = list(events if events is not None else competition.events.select_related("discipline"))
    by_no = {e.lynx_number: e for e in events if e.lynx_number}
    if not by_no:
        return {}
    runs = list(LiveRun.objects.filter(competition=competition, event_no__in=by_no).exclude(photo="")
                .order_by("event_no", "round", "heat"))
    fouls = list(LiveAttempt.objects.filter(competition=competition, event_no__in=by_no, kind__iexact="X").exclude(photo="")
                 .order_by("event_no", "round", "bib", "attempt"))
    if not runs and not fouls:                              # снимков нет: лишних запросов не делаем
        return {}
    labels = _heat_labels(by_no.values())
    bibs = marks.bib_athletes(competition)
    titles = {e.pk: event_titles(e)[0] for e in by_no.values()}
    rounds: dict = {}
    for key in labels:
        rounds.setdefault((key[0], key[2]), []).append(key[1])
    out: dict = {}
    for run in runs:
        event = by_no[run.event_no]
        if event.discipline.group in ("jump_h", "jump_v", "throw"):
            continue
        rnd = run.round
        if (event.pk, rnd, run.heat) not in labels and len(rounds.get((event.pk, run.heat), [])) == 1:
            rnd = rounds[(event.pk, run.heat)][0]          # у вида один круг: номер круга из Lynx не важен
        label = labels.get((event.pk, rnd, run.heat)) or f"Забег {run.heat}"
        out.setdefault(event.pk, {"finish": [], "fouls": []})["finish"].append(
            {"label": label, "url": run.photo.url, "title": f"{titles[event.pk]}, {label.lower()}",
             "top": top3(run, bibs)})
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
