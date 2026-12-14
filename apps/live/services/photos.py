"""Снимки вида для страниц «Результаты» и страницы вида: фотофиниш забегов и кадры заступов.

Снимки лежат у онлайн-данных Lynx (LiveRun.photo, LiveAttempt.photo) и связаны с видом через его номер Lynx."""

from __future__ import annotations

from apps.lynx.models import LiveAttempt, LiveRun
from apps.protocols.models import Heat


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
    labels = _heat_labels(by_no.values())
    rounds: dict = {}
    for key in labels:
        rounds.setdefault((key[0], key[2]), []).append(key[1])
    out: dict = {}
    for run in (LiveRun.objects.filter(competition=competition, event_no__in=by_no).exclude(photo="")
                .order_by("event_no", "round", "heat")):
        event = by_no[run.event_no]
        if event.discipline.group in ("jump_h", "jump_v", "throw"):
            continue
        rnd = run.round
        if (event.pk, rnd, run.heat) not in labels and len(rounds.get((event.pk, run.heat), [])) == 1:
            rnd = rounds[(event.pk, run.heat)][0]          # у вида один круг: номер круга из Lynx не важен
        label = labels.get((event.pk, rnd, run.heat)) or f"Забег {run.heat}"
        out.setdefault(event.pk, {"finish": [], "fouls": []})["finish"].append({"label": label, "url": run.photo.url})
    for a in (LiveAttempt.objects.filter(competition=competition, event_no__in=by_no).exclude(photo="")
              .order_by("event_no", "round", "bib", "attempt")):
        event = by_no[a.event_no]
        out.setdefault(event.pk, {"finish": [], "fouls": []})["fouls"].append(
            {"name": a.name, "team": a.team, "bib": a.bib, "attempt": a.attempt, "url": a.photo.url})
    return out
