"""Подраздел «Прогресс и отбор»: страница с вкладками и выгрузка всей базы результатов в CSV (только администраторы)."""

import csv
from collections import defaultdict

from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db.models import Q
from django.http import StreamingHttpResponse
from django.shortcuts import render
from django.utils import timezone

from apps.accounts.roles import is_federation_admin
from apps.athletes.models import Athlete, Coach, ProtocolResult, is_hand_timed
from apps.competitions.models import Discipline

from . import progress as p
from . import services as s

from .nav import REPLACED, TABS as ALL_TABS, menu, tab_url

TABS = [(c, v[0]) for c, v in ALL_TABS.items() if v[1] == "page"]
SEXES = [("M", "Мужчины"), ("F", "Женщины")]
ORG_BY = [("region", "Области"), ("school", "Учреждения"), ("coach", "Тренеры")]


def _int(value):
    return int(value) if value and str(value).isdecimal() else None


def _admin(request):
    if not is_federation_admin(request.user):
        raise PermissionDenied("Аналитика доступна администраторам федерации")


@login_required
def page(request):
    _admin(request)
    g = request.GET
    if g.get("tab") in REPLACED or (g.get("tab") in ALL_TABS and ALL_TABS[g["tab"]][1] != "page"):
        from django.shortcuts import redirect

        q = g.copy()
        q["tab"] = REPLACED.get(g["tab"], g["tab"])
        return redirect(tab_url(q["tab"]).split("?")[0] + "?" + q.urlencode())
    tab = g.get("tab") if g.get("tab") in dict(TABS) else "data"
    seasons = s.seasons() or [timezone.localdate().year]
    season = _int(g.get("season")) if _int(g.get("season")) in seasons else seasons[0]
    sex = g.get("sex") if g.get("sex") in ("M", "F") else "M"
    disciplines = [d for d in s.disciplines_with_results() if d.group != "relay"]
    d_id = _int(g.get("d")) if _int(g.get("d")) in {d.pk for d in disciplines} else None
    d_id = d_id or next((d.pk for d in disciplines if d.code == "run-100"), disciplines[0].pk if disciplines else None)
    ctx = {"menu": menu(tab), "tab": tab, "seasons": seasons, "season": season, "sex": sex, "sexes": SEXES,
           "disciplines": disciplines, "d": d_id, "query": g.copy(), "built_at": s.built_at()}
    discipline = Discipline.objects.filter(pk=d_id).first()
    if tab in ("curves", "peers") and discipline:
        impls = p.implements(discipline, sex)
        impl = g.get("impl", "") if g.get("impl", "") in {i for i, _ in impls} else impls[0][0]
        ctx.update(discipline=discipline, impls=impls, impl=impl)

    def mark_squads(rows, key="athlete"):
        team = p.squads()
        if not team:
            return
        last = max(y for ys in team.values() for y in ys)
        for r in rows:
            r["squad"] = team.get(r[key].pk, {}).get(last, "")
        ctx["squad_year"] = last

    if tab == "data":
        ctx.update(data=p.data_readiness(), hide_seasons=True)
    elif tab == "curves" and discipline:
        data = p.curves(discipline.pk, sex, ctx["impl"])
        a = Athlete.objects.filter(pk=_int(g.get("a"))).first() if _int(g.get("a")) else None
        chart = {"ages": [r["age"] for r in data["rows"]], "median": [float(r["median"]) for r in data["rows"]],
                 "top10": [float(r["top10"]) for r in data["rows"]], "lower": data["lower"], "unit": data["unit"],
                 "athlete": p.athlete_curve(a, discipline, ctx["impl"]) if a and a.sex == sex else [],
                 "name": a.full_name if a else ""}
        ctx.update(data=data, chart=chart, picked=a, hide_seasons=True)
    elif tab == "peers" and discipline:
        only = g.get("all") != "1"
        data = p.peers(season, discipline.pk, sex, ctx["impl"], only_candidates=only)
        mark_squads(data["rows"])
        ctx.update(data=data, only=only)
    elif tab == "rae":
        ctx["data"] = p.relative_age(season)
    elif tab == "signals":
        kind = g.get("kind") if g.get("kind") in ("gone", "drop", "flat") else ""
        data = p.signals(seasons[0])
        rows = [r for r in data["rows"] if not kind or kind in r["kinds"]]
        mark_squads(rows)
        ctx.update(data=data, rows=rows, kind=kind, season=seasons[0], hide_seasons=True)
    elif tab == "orgs":
        by = g.get("by") if g.get("by") in dict(ORG_BY) else "region"
        sort = g.get("sort") if g.get("sort") in p.ORG_SORTS else "top"
        ctx.update(by=by, org_by=ORG_BY, sort=sort, sorts=p.ORG_SORTS, data=p.organizations(season, by, sort))
    elif tab == "team":
        by = g.get("by") if g.get("by") in dict(ORG_BY) else "region"
        ctx.update(by=by, org_by=ORG_BY, data=p.national_team(season, by))
    elif tab == "goal":
        q = g.get("q", "").strip()
        if q:
            qs = Athlete.objects.exclude(status=Athlete.Status.GUEST)
            for w in q.split():
                qs = qs.filter(Q(last_name__icontains=w) | Q(first_name__icontains=w) | Q(last_name__icontains=w.capitalize()))
            ctx["found"] = qs.select_related("region").order_by("last_name", "first_name")[:30]
        ctx["q"] = q
        a = Athlete.objects.select_related("region", "school").filter(pk=_int(g.get("a"))).first() if _int(g.get("a")) else None
        if a:
            ctx.update(athlete=a, goals=p.athlete_goals(a, season), group=s.group_of(a.birth_date, season),
                       squad_hist=sorted(p.squads().get(a.pk, {}).items()))
    elif tab == "forecast":
        return forecast_tab(request, ctx)
    elif tab == "olympics":
        return olympics_tab(request, ctx)
    return render(request, "analytics/progress.html", ctx)


FORECAST_HEADER = ["ID спортсмена", "ФИО", "Год рождения", "Пол", "Группа", "Регион", "Состав", "Вид", "Снаряд/барьеры",
                   "СБ прошлого сезона", "Стартов", "ЛР", "Год ЛР", "Место в стране", "Прогноз", "Вероятно: хуже", "Вероятно: лучше", "Широкий (80%): хуже",
                   "Широкий (80%): лучше",
                   "Изменение, %", "Похожих случаев", "Отбор", "Норматив", "Вероятность норматива, %",
                   "8-е место", "Вероятность финала, %", "Финалы ЧМ/ЧЕ (прогноз 8-го места, вероятность, вероятность медали)"]


def _pct(v):
    return "" if v is None else round(v * 100)


def _champ_table(target, only_code, sex):
    """Тенденции финалов ЧМ и ЧЕ по видам из прогноза: строка — вид и пол, колонки — ЧМ и ЧЕ."""
    from .champs import trends
    from .progress import fmt

    by_code = {d.code: d for d in Discipline.objects.all()}
    out = {}
    for (champ, code, sx), t in trends(target).items():
        if (sex and sx != sex) or (only_code and code != only_code) or code not in by_code:
            continue
        d = by_code[code]
        row = out.setdefault((d.sort_order, d.name, sx), {"discipline": d, "sex": sx})
        cell = {"year": t["year"], "history": t["history"]}
        for place in ("first", "third", "eighth"):
            pr = t[place]
            cell[place] = fmt(pr["value"], t["unit"]) if pr else "—"
            cell[place + "_per10"] = pr.get("per10") if pr else None
        last = t["history"][-1]
        cell["last"] = last
        row[champ] = cell
    return [out[k] for k in sorted(out)]


def forecast_tab(request, ctx):
    from . import forecast as f

    g = request.GET
    default = f.default_target()
    target = _int(g.get("target")) if _int(g.get("target")) in range(default - 8, default + 2) else default
    data = f.forecast(target)
    names = {d.pk: d for d in Discipline.objects.filter(pk__in={r["discipline"] for r in data["rows"]})}
    sex = g.get("sex") if g.get("sex") in ("M", "F") else ""
    d_id = _int(g.get("d"))
    only = g.get("only") if g.get("only") in ("squad", "std") else ""
    rows = [r for r in data["rows"] if (not sex or r["sex"] == sex) and (not d_id or r["discipline"] == d_id)
            and (only != "squad" or r["squad"]) and (only != "std" or r["checks"])]
    for r in rows:
        r["d"] = names[r["discipline"]]
    if g.get("csv"):
        writer = csv.writer(_Echo(), delimiter=";")

        def stream():
            yield "\ufeff"
            yield writer.writerow(FORECAST_HEADER)
            for r in rows:
                base = [r["athlete"], r["name"], r["birth"], r["sex"], r["group"], r["region"], r["squad"], r["d"].name,
                        r["implement"], r["sb"], r["sb_starts"], r["pb"], r["pb_year"], r["rank"], r["expected"], r["lo50"], r["hi50"], r["lo"], r["hi"],
                        str(r["pct"]).replace(".", ","), r["n"]]
                finals = "; ".join(f"{x['name']}: {x['mark']} — {_pct(x['p'])}%, медаль {_pct(x['p_medal'])}%"
                                   for x in r["finals"])
                for c in r["checks"] or [None]:
                    extra = ["", "", "", "", ""] if c is None else [c["name"], c["mark"], _pct(c["p"]), c["final"],
                                                                    _pct(c["p_final"])]
                    yield writer.writerow(base + extra + [finals])
        response = StreamingHttpResponse(stream(), content_type="text/csv; charset=utf-8")
        response["Content-Disposition"] = f'attachment; filename="bfla-forecast-{target}.csv"'
        return response
    ctx["champs"] = _champ_table(target, names[d_id].code if d_id in names else "", sex)
    used = sorted({r["discipline"] for r in data["rows"]}, key=lambda k: (names[k].sort_order, names[k].name))
    ctx.update(data=data, rows=rows, target=target, targets=[default - 1, default], f_sex=sex, f_d=d_id, only=only,
               f_disciplines=[names[k] for k in used], hide_seasons=True)
    return render(request, "analytics/progress.html", ctx)


OLYMPICS_HEADER = ["ID спортсмена", "ФИО", "Год рождения", "Возраст на Играх", "Пол", "Регион", "Состав", "Вид",
                   "Норматив LA28", "Зона рейтинга (оценка)", "ЛР", "Год ЛР", "СБ прошлого сезона", "СБ базового сезона",
                   "Стартов", "Лучший за 2 сезона", "До норматива, %", "До норматива", "Нужно в год, %",
                   "Обычно прибавляют в год, %", "Прогноз лучшего за окно", "Вероятно: хуже", "Вероятно: лучше",
                   "Вероятность норматива, %", "Вероятность норматива или зоны рейтинга, %",
                   "Вероятность отбора (≤3 от страны), %", "Вероятность финала, %", "Вывод"]


def olympics_tab(request, ctx):
    from . import olympics as o

    g = request.GET
    data = o.olympics()
    sex = g.get("sex") if g.get("sex") in ("M", "F") else ""
    code = g.get("ev") if g.get("ev") in o.EVENTS else ""
    show = g.get("show") if g.get("show") in ("chance", "all") else "chance"
    names = {d.pk: d for d in Discipline.objects.filter(pk__in={e["discipline"] for e in data["events"]})}
    rows = [r for r in data["rows"] if (not sex or r["sex"] == sex) and (not code or r["code"] == code)
            and (show == "all" or code or (r.get("p_sel") or 0) >= 0.05 or r["gap"] <= 0)]
    rows.sort(key=lambda r: (-(r.get("p_sel") or 0), r["gap"]))
    for r in rows:
        r["d"] = names[r["discipline"]]
    events = [e for e in data["events"] if (not sex or e["sex"] == sex)]
    for e in events:
        e["d"] = names[e["discipline"]]
    if g.get("csv"):
        writer = csv.writer(_Echo(), delimiter=";")

        def num(v):
            return "" if v is None else str(v).replace(".", ",")

        def stream():
            yield "\ufeff"
            yield writer.writerow(OLYMPICS_HEADER)
            for r in rows:
                ev = next(e for e in data["events"] if e["code"] == r["code"] and e["sex"] == r["sex"])
                yield writer.writerow([r["athlete"], r["name"], r["birth"], r["age"], r["sex"], r["region"], r["squad"],
                                       r["d"].name, ev["std"], ev["zone"], r["pb"], r["pb_year"], r["sb_prev"], r["sb"],
                                       r["starts"], r["best"], num(r["gap"]), r["gap_abs"], num(r.get("need_year")),
                                       num(r.get("typical_year")), r.get("expected", ""), r.get("lo50", ""),
                                       r.get("hi50", ""), _pct(r.get("p_std")), _pct(r.get("p_zone")),
                                       _pct(r.get("p_sel")), _pct(r.get("p_final")), r["status_label"]])
        response = StreamingHttpResponse(stream(), content_type="text/csv; charset=utf-8")
        response["Content-Disposition"] = 'attachment; filename="bfla-la28.csv"'
        return response
    tiles = {
        "std": sum(1 for r in data["rows"] if r["gap"] <= 0),
        "high": sum(1 for r in data["rows"] if (r.get("p_sel") or 0) >= 0.5),
        "mid": sum(1 for r in data["rows"] if 0.2 <= (r.get("p_sel") or 0) < 0.5),
        "events": sum(1 for e in data["events"] if e["p_any"] >= 0.5),
    }
    ctx.update(o=o, data=data, rows=rows, events=events, f_sex=sex, f_ev=code, show=show, tiles=tiles,
               ev_choices=[(e["code"], names[e["discipline"]].name) for e in data["events"] if e["sex"] == "M" or
                           not any(x["code"] == e["code"] and x["sex"] == "M" for x in data["events"])],
               hide_seasons=True)
    return render(request, "analytics/progress.html", ctx)


class _Echo:
    def write(self, value):
        return value


EXPORT_HEADER = ["ID спортсмена", "Фамилия", "Имя", "Отчество", "Пол", "Дата рождения", "Регион", "Учреждение",
                 "Тренеры", "Вид", "Код вида", "Снаряд/барьеры", "Результат", "Значение", "Ветер", "Ручное время",
                 "Дата", "Сезон", "Соревнование", "Уровень", "Помещение", "Раунд", "Место", "Файл протокола"]


def export_rows(season=None):
    """Вся база результатов одной таблицей: спортсмен, вид, результат и всё, что нужно для аналитики."""
    from apps.athletes.models import ArchiveCompetition

    coaches = defaultdict(list)
    names = {c.pk: str(c) for c in Coach.objects.all()}
    current = defaultdict(set)
    for a, c in Coach.current_athletes.through.objects.values_list("athlete_id", "coach_id"):
        current[a].add(c)
    for a, c in Coach.athletes.through.objects.values_list("athlete_id", "coach_id"):
        coaches[a].append(names.get(c, "") + ("" if not current.get(a) or c in current[a] else " (прежний)"))
    disciplines = {d.pk: d for d in Discipline.objects.all()}
    levels = dict(ArchiveCompetition.Level.choices)
    qs = ProtocolResult.objects.exclude(athlete__status=Athlete.Status.GUEST).order_by("date", "id")
    if season:
        qs = qs.filter(date__year=season)
    yield EXPORT_HEADER
    for row in qs.values_list("athlete_id", "athlete__last_name", "athlete__first_name", "athlete__middle_name",
                              "athlete__sex", "athlete__birth_date", "athlete__region__name", "athlete__school__name",
                              "discipline_id", "implement", "result", "value", "wind", "date", "competition",
                              "archive_competition__level", "archive_competition__indoor", "round", "place",
                              "source").iterator(chunk_size=5000):
        (a, last, first, middle, sex, birth, region, school, d_id, impl, result, value, wind, day, comp, level, indoor,
         rnd, place, source) = row
        d = disciplines[d_id]
        yield [a, last, first, middle, sex, birth.strftime("%d.%m.%Y"), region or "", school or "", "; ".join(coaches.get(a, [])),
               d.name, d.code, impl, result, "" if value is None else str(value).replace(".", ","),
               "" if wind is None else str(wind).replace(".", ","), "да" if is_hand_timed(d, result) else "",
               day.strftime("%d.%m.%Y"), day.year, comp, levels.get(level, ""),
               "" if indoor is None else ("да" if indoor else "нет"), rnd, "" if place is None else place, source]


@login_required
def export(request):
    _admin(request)
    season = _int(request.GET.get("season"))
    writer = csv.writer(_Echo(), delimiter=";")

    def stream():
        yield "﻿"                                   # Excel открывает UTF-8 только с BOM
        for row in export_rows(season):
            yield writer.writerow(row)
    name = f"bfla-results-{season or 'all'}-{timezone.localdate():%Y%m%d}.csv"
    response = StreamingHttpResponse(stream(), content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = f'attachment; filename="{name}"'
    return response
