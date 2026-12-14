"""Итоговый протокол чемпионата ветеранов: таблица по возрастным группам, как в протоколах ЧРБ среди ветеранов 2026.

Колонки: место в группе, №, фамилия, дата рождения, полных лет, команда, результат, коэффициент WMA,
абсолютный результат, место в абсолюте, очки команде. Над каждой группой — строка «Возрастная группа 60-64»
и снаряд группы («ядро 5 кг»). Вне конкурса: место «в/к»."""

from __future__ import annotations

from decimal import Decimal

from django.utils.html import format_html

from apps.scoring.services import masters as M

from . import result_doc as rd
from .results import format_time

STEP = Decimal("0.01")
AGE_MM, COEF_MM, ABS_MM, ABSPL_MM = 8, 12, 16, 9


def event_day(event, items):
    days = sorted(i.heat.start_at.date() for i in items if getattr(i.heat, "start_at", None))
    return days[0] if days else event.competition.start_date


def graded_text(value: Decimal | None, lower: bool) -> str:
    if value is None:
        return ""
    return format_time(value) if lower else f"{value:.2f}"


def team_of(item) -> str:
    row = item.entry_row
    return (row.team or getattr(item, "affiliation", "") or "").strip()


def lines(event, items) -> list[M.Line]:
    """Строки ветеранов из итогового протокола вида (overall_items): группа, коэффициент, места."""
    competition = event.competition
    d = event.discipline
    out = []
    for item in items:
        value = item.result_value if not item.status and item.result_value is not None else None
        out.append(M.Line(key=item, sex=item.athlete.sex, birth=item.athlete.birth_date, value=value,
                          team=team_of(item), order=item.place or 0))
    return M.rank_lines(out, event_day(event, items), d.code, d.lower_is_better, STEP, competition.masters_min_age)


def wa_points(event, line: M.Line) -> int:
    """Очки команде: таблицы World Athletics за абсолютный результат (метание веса — таблица WMA)."""
    from apps.scoring.services import wa

    if line.graded is None or line.group is None or line.group.out_of_competition:
        return 0
    code = event.discipline.code
    if code == "weight-throw":
        return M.weight_points(line.sex, line.graded)
    try:
        return wa.points(line.sex, code, line.graded)
    except Exception:  # noqa: BLE001 — вида нет в таблицах WA: очков нет
        return 0


def masters_table(b, items, *, team: bool) -> rd.Table:
    event = b["event"]
    lower = event.discipline.lower_is_better
    indoor = event.competition.is_indoor
    cols = [rd.Col("М", rd.PL_MM, "pl"), rd.Col("№", rd.BIB_MM, "c"), rd.Col("Фамилия, имя", rd.NAME_MM),
            rd.Col("Дата рожд.", rd.DOB_MM), rd.Col("Лет", AGE_MM, "c"), rd.Col("Команда", None),
            rd.Col("Результат", rd.RES_MM, "l"), rd.Col("Коэф.", COEF_MM, "r"), rd.Col("Абс.", ABS_MM, "r"),
            rd.Col("М абс.", ABSPL_MM, "c")]
    if team:
        cols.append(rd.Col("Очки", rd.PTS_MM, "r"))
    t = rd.Table(cols, kind="masters")
    current = None
    for ln in lines(event, items):
        item = ln.key
        if ln.group is not None and (ln.group.sex, ln.group.low) != current:
            current = (ln.group.sex, ln.group.low)
            spec = M.implement_title(ln.sex, event.discipline.code, ln.age, indoor)
            t.rows.append({"group": ln.group.title + (f" · {spec}" if spec else ""), "span": len(cols)})
        vk = ln.group is not None and ln.group.out_of_competition
        if ln.group is not None:
            item.masters_place = f"{ln.group.label}, " + ("в/к" if vk else str(ln.place or item.result or "—"))
        name = item.athlete.full_name
        cells = [rd._cell("" if vk else (ln.place or ""), "pl"),
                 rd._cell(item.entry_row.bib or "", "num c bib"), rd._cell(name, rd.name_cls(name)),
                 rd._cell(rd.dob(item.athlete), "num sm"), rd._cell(ln.age if ln.age is not None else "", "num c"),
                 rd.team_cell(ln.team), rd._cell(rd.result_cell(item, "", b.get("nr_mark", "NR")), "res"),
                 rd._cell(f"{ln.coef:.4f}".replace(".", ",") if ln.coef is not None else "", "num r dim"),
                 rd._cell(graded_text(ln.graded, lower), "num r"),
                 rd._cell("в/к" if vk else (ln.abs_place or ""), "c")]
        if team:
            pts = wa_points(event, ln)
            cells.append(rd._cell(format_html("<b>{}</b>", pts) if pts else "", "num r"))
        medal = rd.MEDAL.get(ln.place) if ln.place and not vk else ""
        t.rows.append({"cls": medal or "", "cells": cells})
    return t


# ─── командный зачёт ветеранов ──────────────────────────────────────────────────────────────────────

def competition_standings(competition, official_only: bool = True) -> dict:
    """Итог команд (мужчины, женщины, сумма, место) и зачётные результаты каждой команды с очками."""
    from apps.scoring.services import standings as S

    heats = S.competition_heats(competition)
    results, info = [], {}
    for event in competition.events.select_related("discipline", "age_group"):
        if official_only and event.results_official_at is None:
            continue
        if event.discipline.group in ("relay", "combined"):
            continue
        for ln in lines(event, S.overall_items(event, heats.get(event.pk, []))):
            pts = wa_points(event, ln)
            if not pts or not ln.team:
                continue
            item = ln.key
            results.append(M.Scored(key=item.pk, team=ln.team, sex=ln.sex, points=pts))
            info[item.pk] = {"event": event.discipline.short_name or event.discipline.name, "place": ln.place,
                             "name": item.athlete.full_name, "group": ln.group.label, "result": item.result,
                             "coef": f"{ln.coef:.4f}".replace(".", ",") if ln.coef is not None else "",
                             "graded": graded_text(ln.graded, event.discipline.lower_is_better), "points": pts}
    rows = M.team_standings(results, competition.masters_best_men, competition.masters_best_women)
    teams = []
    for t in rows:
        counted = sorted(t.counted, key=lambda s: (s.sex != "M", -s.points))
        teams.append({"team": t.team, "men": t.men, "women": t.women, "total": t.total, "place": t.place,
                      "details": [{**info[s.key], "sex": s.sex} for s in counted]})
    return {"masters": True, "teams": teams, "best_men": competition.masters_best_men,
            "best_women": competition.masters_best_women}
