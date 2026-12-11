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
    elif tab == "champ_forecast":
        return champ_forecast_tab(request, ctx)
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


QUALIFY_HEADER = ["Цель", "Вид", "Пол", "ID спортсмена", "Спортсмен", "Год рождения", "Возраст в год старта", "Регион",
                  "Состав", "Норматив", "Лучший за 2 сезона", "До норматива, %", "Форма (EWMA)", "Пик формы",
                  "Форма, очки", "Пик, очки", "Разброс σ, очки", "Стартов за 2 года", "Очки рейтинга сейчас",
                  "Выступлений в зачёт (из K)", "K", "Порог рейтинга μ", "Порог σ", "До порога, очки",
                  "Календарь окна", "Вероятность норматива, %", "Вероятность рейтинга, %",
                  "Вероятность отбора лично, %", "Вероятность отбора (≤3 от страны), %", "Зона",
                  "Отбор при открытом календаре (F→C), %", "Дефицит календаря, п.п.", "Медиана очков рейтинга в окне"]


def _cal_text(cal):
    return ", ".join(f"{c}×{n}" for c, n in cal.items() if n) or "нет стартов"


def qualify_tab(request, ctx):
    """Отбор на ЧМ-2027 и ОИ-2028: теневой рейтинг, дефицит календаря, конструктор календаря, выгрузки."""
    from django.http import HttpResponse, JsonResponse
    from django.template.loader import render_to_string

    from . import qualify as q

    g = request.GET
    target = g.get("target") if g.get("target") in q.TARGETS else "og28"
    data = q.qualify(target)
    sex = g.get("sex") if g.get("sex") in ("M", "F") else ""
    code = g.get("ev") if g.get("ev") in q.TARGETS[target]["events"] else ""
    zone = g.get("zone") if g.get("zone") in ("green", "bubble", "reserve", "out", "all") else ""
    ev_by = {(e["code"], e["sex"]): e for e in data["events"]}
    rows = [r for r in data["rows"] if (not sex or r["sex"] == sex) and (not code or r["code"] == code)
            and (zone == "all" or (r["zone"] == zone if zone else (code or r["zone"] != "out")))]
    for r in rows:
        r["ev_name"] = ev_by[(r["code"], r["sex"])]["name"]
        r["cut"] = ev_by[(r["code"], r["sex"])]["cut_mu"]
    # сортировка кандидатов по любому столбцу: ?sort=код&dir=asc|desc (повторный щелчок — в другую сторону)
    order = list(q.TARGETS[target]["events"])
    zones = [z for z, _l, _p in q.ZONES]
    big = float("inf")
    sorts = {
        "ev": ("Вид", "", lambda r: (order.index(r["code"]), r["sex"] != "M", -r["p_sel"]), False),
        "name": ("Спортсмен", "", lambda r: r["name"], False),
        "sel": ("Отбор", "num", lambda r: r["p_sel"], True),
        "zone": ("Зона", "", lambda r: (zones.index(r["zone"]), -r["p_sel"]), False),
        "std": ("Норматив", "num", lambda r: r["p_std"], True),
        "rank": ("Рейтинг", "num", lambda r: r["p_rank"], True),
        "open": ("Открытый календарь", "num", lambda r: r["p_sel_open"], True),
        "now": ("Очки сейчас / порог", "num",
                lambda r: r["to_cut"] if r.get("to_cut") is not None else -big, True),
        "form": ("Форма (пик)", "num", lambda r: r["mu"], True),
        "best": ("Лучший / до норматива", "num", lambda r: r["gap"], False),
        "cal": ("Календарь окна", "", lambda r: sum(r["calendar"].values()), True),
    }
    sort = g.get("sort") if g.get("sort") in sorts else "sel"
    desc = {"asc": False, "desc": True}.get(g.get("dir"), sorts[sort][3])
    rows.sort(key=sorts[sort][2], reverse=desc)
    heads = [{"code": c, "label": v[0], "cls": v[1], "active": c == sort,
              "arrow": ("↓" if desc else "↑") if c == sort else "",
              "dir": ("asc" if desc else "desc") if c == sort else ("desc" if v[3] else "asc")}
             for c, v in sorts.items()]
    view = g.get("view") if g.get("view") in ("cand", "events", "how") else "cand"
    if g.get("a"):
        view = "cand"
    fmt_ = g.get("fmt")
    if fmt_ in ("csv", "xlsx", "json", "pdf"):
        def line(r):
            e = ev_by[(r["code"], r["sex"])]
            return [data["short"], e["name"], "Ж" if r["sex"] == "F" else "М", r["athlete"], r["name"], r["birth"],
                    r["age"], r["region"], r["squad"], e["std"], r["best"], r["gap"], r["mu_result"],
                    r["peak_result"], r["mu"], r["peak"], r["sigma"], r["starts2y"], r["score_now"], r["n_now"],
                    r["k"], e["cut_mu"], e["cut_sigma"], r["to_cut"], _cal_text(r["calendar"]),
                    round(r["p_std"] * 100, 1), round(r["p_rank"] * 100, 1), round(r["p_qual"] * 100, 1),
                    round(r["p_sel"] * 100, 1), r["zone_label"], round(r["p_sel_open"] * 100, 1),
                    round(r["deficit"] * 100, 1), r["score_med"]]
        name = f"bfla-otbor-{target}"
        if fmt_ == "json":
            skip = {"inp", "hist", "hist_open", "ev_name"}
            body = {"target": data["name"], "today": data["today"], "sims": data["sims"],
                    "events": [{k: v for k, v in e.items() if k != "inp"} for e in data["events"]
                               if (not sex or e["sex"] == sex) and (not code or e["code"] == code)],
                    "athletes": [{k: v for k, v in r.items() if k not in skip} for r in rows],
                    "validation": data["validation"]}
            resp = JsonResponse(body, json_dumps_params={"ensure_ascii": False, "indent": 1})
            resp["Content-Disposition"] = f'attachment; filename="{name}.json"'
            return resp
        if fmt_ == "csv":
            writer = csv.writer(_Echo(), delimiter=";")

            def num(v):
                return "" if v is None else str(v).replace(".", ",") if isinstance(v, float) else v

            def stream():
                yield "\ufeff"
                yield writer.writerow(QUALIFY_HEADER)
                for r in rows:
                    yield writer.writerow([num(v) for v in line(r)])
            resp = StreamingHttpResponse(stream(), content_type="text/csv; charset=utf-8")
            resp["Content-Disposition"] = f'attachment; filename="{name}.csv"'
            return resp
        if fmt_ == "xlsx":
            from io import BytesIO

            from openpyxl import Workbook
            wb = Workbook()
            ws = wb.active
            ws.title = "Кандидаты"
            ws.append(QUALIFY_HEADER)
            for r in rows:
                ws.append(line(r))
            ws2 = wb.create_sheet("Виды")
            ws2.append(["Вид", "Пол", "Норматив", "Очки норматива", "Квота", "K", "Порог μ", "Порог σ",
                        "Дата рейтинга", "Окно", "Ожидаемо (≤3)", "Ожидаемо при открытом календаре"])
            for e in data["events"]:
                ws2.append([e["name"], "Ж" if e["sex"] == "F" else "М", e["std"], e["std_pts"], e["quota"], e["k"],
                            e["cut_mu"], e["cut_sigma"], e["cut_date"], e["window"], e["expected"],
                            e["expected_open"]])
            for sh in (ws, ws2):
                sh.freeze_panes = "A2"
            buf = BytesIO()
            wb.save(buf)
            resp = HttpResponse(buf.getvalue(),
                                content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
            resp["Content-Disposition"] = f'attachment; filename="{name}.xlsx"'
            return resp
        from weasyprint import HTML
        html = render_to_string("analytics/qualify_pdf.html", {"data": data, "rows": rows[:400], "q": q})
        resp = HttpResponse(HTML(string=html).write_pdf(), content_type="application/pdf")
        resp["Content-Disposition"] = f'attachment; filename="{name}.pdf"'
        return resp

    # Карточка спортсмена: распределение очков рейтинга против порога и конструктор календаря
    detail = None
    a = _int(g.get("a"))
    if a and code and sex:
        row = next((r for r in data["rows"] if r["athlete"] == a and r["code"] == code and r["sex"] == sex), None)
        if row:
            e = ev_by[(code, sex)]
            cal = dict(row["calendar"])
            custom = any(f"cal_{c}" in g for c in q.CALENDAR_CATS)
            if custom:
                cal = {c: min(_int(g.get(f"cal_{c}")) or 0, 30) for c in q.CALENDAR_CATS}
                others = {r["athlete"]: r["inp"] for r in data["rows"] if r["code"] == code and r["sex"] == sex}
                res = q.run_event(e["inp"], others, calendars={a: cal})[a]
            else:
                res = row
            detail = {"row": row, "ev": e, "cal": cal, "custom": custom, "res": res,
                      "cats": [(c, q.CAT_LABEL[c], cal.get(c, 0)) for c in q.CALENDAR_CATS],
                      "chart": {"now": res["hist"], "open": res["hist_open"], "cut": e["cut_mu"],
                                "sigma": e["cut_sigma"]}}
    tiles = {z: sum(1 for r in data["rows"] if r["zone"] == z) for z in ("green", "bubble", "reserve")}
    events = [e for e in data["events"] if not sex or e["sex"] == sex]
    ctx.update(q=q, data=data, rows=rows, events=events, f_sex=sex, f_ev=code, f_zone=zone, tiles=tiles,
               detail=detail, target=target, mode="qualify", heads=heads, view=view,
               ev_choices=list(dict.fromkeys((e["code"], e["name"]) for e in data["events"])), hide_seasons=True)
    return render(request, "analytics/progress.html", ctx)


def olympics_tab(request, ctx):
    from . import olympics as o

    if request.GET.get("mode") != "progress":
        return qualify_tab(request, ctx)
    from . import qualify as q
    ctx.update(mode="progress", targets=[(c, t["short"]) for c, t in q.TARGETS.items()])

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


def champ_forecast_tab(request, ctx):
    """Прогноз чемпионата РБ в помещении: вид и пол, год (прошлые — проверка с фактом)."""
    from . import champ_forecast as cf

    g = request.GET
    today = timezone.localdate()
    events = cf.events()
    code = g.get("ev") if g.get("ev") in {d.code for d in events} else "run-60"
    sex = g.get("sex") if g.get("sex") in ("M", "F") else "M"
    held = cf.champ_years()
    target = cf.target_year(held, today)
    years = [target] + sorted((y for y in held if y < target), reverse=True)[:8]
    year = _int(g.get("year")) if _int(g.get("year")) in years else target
    data = cf.event_forecast(code, sex, year, today)
    ctx.update(cf=data, cf_events=events, cf_code=code, cf_years=years, cf_year=year, cf_target=target, f_sex=sex,
               cf_acc=cf.accuracy(target), hide_seasons=True)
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
