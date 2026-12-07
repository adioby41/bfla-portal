"""Аналитика результатов: одна страница с вкладками, только для администраторов федерации."""

from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db.models import Q
from django.shortcuts import redirect, render

from apps.accounts.models import Region
from apps.accounts.roles import is_federation_admin
from apps.athletes.models import Athlete
from apps.competitions.models import Discipline

from . import services as s

TABS = [("pulse", "Пульс"), ("overview", "Обзор"), ("leaders", "Лидеры сезона"), ("athlete", "Спортсмен"), ("regions", "Регионы"),
        ("ranks", "Разряды"), ("calendar", "Календарь формы"), ("competitions", "Соревнования"),
        ("rank_audit", "Разряды к оформлению"), ("records", "Охота за рекордами"), ("champs", "Чемпионаты"),
        ("alltime", "Все времена"), ("control", "Контроль")]
# Вкладки, перенесённые в подраздел «Прогресс и отбор» (план аналитики 07.12.2026): считаются здесь же,
# а в меню показываются вместе с вкладками подраздела.
PROGRESS_TABS = [("age", "Возраст и отсев"), ("coaches", "Тренеры и учреждения"), ("depth", "Глубина вида"),
                 ("standards", "Нормативы отбора"), ("stability", "Стабильность"), ("juniors", "Юниоры → взрослые"),
                 ("talents", "Таланты"), ("reserve", "Резерв и отсев"), ("quality", "Аномалии результатов")]
SEXES = [("M", "Мужчины"), ("F", "Женщины")]
# «Все времена»: стандартные виды кнопками (стадион, затем манеж); остальные — в списке «Другие виды»
_STD = [("run-100", "100 м"), ("run-200", "200 м"), ("run-400", "400 м"), ("run-800", "800 м"), ("run-1500", "1500 м"),
        ("run-5000", "5000 м"), ("run-10000", "10 000 м"), ("@h", ""), ("hurdles-400", "400 м с/б"),
        ("steeple-3000", "3000 м с/п"), ("high-jump", "Высота"), ("pole-vault", "Шест"), ("long-jump", "Длина"),
        ("triple-jump", "Тройной"), ("shot-put", "Ядро"), ("discus", "Диск"), ("hammer", "Молот"), ("javelin", "Копьё"),
        ("@c", ""), ("walk-20km", "Ходьба 20 км"), ("walk-35km", "Ходьба 35 км"), ("half-marathon", "Полумарафон"),
        ("marathon", "Марафон"), ("run-60", "60 м (манеж)"), ("hurdles-60", "60 м с/б (манеж)")]
ALLTIME_M = [{"@h": ("hurdles-110", "110 м с/б"), "@c": ("combined-10", "Десятиборье")}.get(c, (c, l)) for c, l in _STD]
ALLTIME_F = [{"@h": ("hurdles-100", "100 м с/б"), "@c": ("combined-7", "Семиборье")}.get(c, (c, l)) for c, l in _STD]
DISCIPLINE_GROUPS = [("", "Все виды"), ("run", "Бег"), ("hurdles", "Барьеры"), ("steeple", "С/п"), ("walk", "Ходьба"),
                     ("jump_h", "Прыжки горизонт."), ("jump_v", "Прыжки вертик."), ("throw", "Метания")]


def _int(value):
    return int(value) if value and str(value).isdecimal() else None


@login_required
def analytics(request):
    if not is_federation_admin(request.user):
        raise PermissionDenied("Аналитика доступна администраторам федерации")
    if request.method == "POST" and request.POST.get("anomaly_ok"):
        ids = [int(x) for x in request.POST.get("anomaly_ok").split(",") if x.strip().isdecimal()]
        s.mark_anomalies_ok(ids, request.user)
        return redirect(request.get_full_path())
    g = request.GET
    tab = g.get("tab") if g.get("tab") in dict(TABS + PROGRESS_TABS) else "pulse"
    seasons = s.seasons() or [2026]
    season = _int(g.get("season")) if _int(g.get("season")) in seasons else seasons[0]
    sex = g.get("sex") if g.get("sex") in ("M", "F") else "M"
    group = g.get("group") if g.get("group") in s.GROUPS else ""
    region_id = _int(g.get("region"))
    disciplines = list(s.disciplines_with_results())
    discipline_id = _int(g.get("d")) or (next((d.pk for d in disciplines if d.code == "run-100"), None)
                                          or (disciplines[0].pk if disciplines else None))
    from .progress_views import nav

    in_progress = tab in dict(PROGRESS_TABS)
    ctx = {"nav": nav(tab, "index") if in_progress else [(f"?tab={c}", label, c == tab) for c, label in TABS],
           "in_progress": in_progress, "tab": tab, "seasons": seasons, "season": season, "sex": sex, "sexes": SEXES,
           "group": group, "groups": [(c, s.GROUP_LABELS[c]) for c in s.GROUPS], "region": region_id,
           "regions": Region.objects.order_by("sort_order", "name"), "disciplines": disciplines, "d": discipline_id,
           "query": g.copy(), "built_at": s.built_at()}

    if tab == "pulse":
        any_sex = g.get("sex") not in ("M", "F")
        ctx.update(any_sex=any_sex, data=s.pulse(season, "" if any_sex else sex, _int(g.get("d"))))
    elif tab == "reserve":
        ctx["data"] = s.reserve(season, seasons[0])
    elif tab == "control":
        ctx.update(data=s.control(seasons[0]), season=seasons[0], hide_seasons=True)
    elif tab == "overview":
        ctx["data"] = s.overview()
    elif tab == "leaders" and discipline_id:
        hand = False          # ручной хронометраж в лидеры не идёт
        implement = g.get("impl", "")
        ctx.update(hand=hand, impl=implement,
                   data=s.leaders(season, discipline_id, sex, group, region_id, hand=hand, implement=implement),
                   discipline=Discipline.objects.get(pk=discipline_id))
    elif tab == "athlete":
        q = g.get("q", "").strip()
        a, b = _int(g.get("a")), _int(g.get("b"))
        if q:
            words = q.split()
            qs = Athlete.objects.exclude(status=Athlete.Status.GUEST)
            for w in words:
                qs = qs.filter(Q(last_name__icontains=w) | Q(first_name__icontains=w) | Q(last_name__icontains=w.capitalize()))
            ctx["found"] = qs.select_related("region").order_by("last_name", "first_name")[:30]
        ctx["q"] = q
        if a:
            athlete = Athlete.objects.select_related("region").filter(pk=a).first()
            if athlete:
                own = list(Discipline.objects.filter(pk__in=athlete.protocol_results.exclude(value=None)
                                                     .values_list("discipline_id", flat=True)).order_by("sort_order"))
                other = Athlete.objects.filter(pk=b).first() if b else None
                common = s.common_disciplines(athlete, other) if other else own
                d_id = _int(g.get("ad")) if _int(g.get("ad")) in {d.pk for d in common} else (common[0].pk if common else None)
                ctx.update(athlete=athlete, other=other, own=own, common=common, ad=d_id,
                           profile=s.athlete_profile(athlete, season),
                           prog=s.progression(athlete, d_id) if d_id else None,
                           prog_other=s.progression(other, d_id) if other and d_id else None)
    elif tab == "regions":
        rsex = g.get("sex") if g.get("sex") in ("M", "F") else None
        ctx["any_sex"] = rsex is None
        ctx["rview"] = "years" if g.get("view") == "years" else "season"
        if ctx["rview"] == "years":
            metric = g.get("m") if g.get("m") in dict(s.REGION_METRICS) else "top"
            yd = s.regions_by_year(rsex)
            yd = {"years": yd["years"], "rows": [{"region": r["region"], "values": r[metric]} for r in yd["rows"]]}
            ctx.update(years_data=yd, metric=metric, metrics=s.REGION_METRICS,
                       metric_label=dict(s.REGION_METRICS)[metric], hide_seasons=True)
        else:
            ctx["data"] = s.regions(season, rsex)
    elif tab == "ranks":
        by = g.get("by") if g.get("by") in ("region", "school", "coach") else "region"
        if g.get("view") == "years":
            rname = g.get("rname") if Region.objects.filter(name=g.get("rname")).exists() else ""
            ctx.update(by="region", rview="years", rname=rname, hide_seasons=True, years_data=s.ranks_by_year(rname or None))
        else:
            ctx.update(by=by, rview="season", data=s.ranks_summary(season, by))
    elif tab == "age":
        ctx.update(pyramid=s.age_pyramid(season, region_id), drop=s.dropout(season) if season - 1 in seasons else None)
    elif tab == "coaches":
        by = g.get("by") if g.get("by") in ("coach", "school") else "coach"
        ctx.update(by=by, data=s.coaches_and_schools(season, by), has_prev=season - 1 in seasons)
    elif tab == "depth":
        ctx.update(data=s.depth(season, sex, group or "SEN"), depth_group=group or "SEN")
    elif tab == "standards":
        ctx["data"] = s.standards()
    elif tab == "calendar":
        dg = g.get("dg") if g.get("dg") in dict(DISCIPLINE_GROUPS) else ""
        ctx.update(dg=dg, dgroups=DISCIPLINE_GROUPS, data=s.form_calendar(season, dg, group))
    elif tab == "stability" and discipline_id:
        ctx.update(data=s.stability(season, discipline_id, sex, group), discipline=Discipline.objects.get(pk=discipline_id))
    elif tab == "competitions":
        level, indoor = g.get("level", ""), g.get("indoor", "")
        ctx.update(level=level, indoor=indoor, data=s.competitions(season, level, indoor))
    elif tab == "rank_audit":
        minimum = g.get("min") if g.get("min") in s.RANK_ORDER else "КМС"
        ctx.update(minimum=minimum, rank_choices=s.RANK_ORDER[:6], data=s.rank_audit(season, minimum))
    elif tab == "records":
        cat = g.get("cat") if g.get("cat") in ("RB", "U23", "U20", "U18") else "RB"
        ctx.update(cat=cat, data=s.record_hunt(seasons[0], cat), season=seasons[0], hide_seasons=True)
    elif tab == "champs":
        codes = ALLTIME_M if sex == "M" else ALLTIME_F
        by_code = {x.code: x for x in Discipline.objects.filter(code__in=[c for c, _ in codes])}
        standard = [(by_code[c], label) for c, label in codes if c in by_code]
        indoor = g.get("indoor") == "1"
        dsel = Discipline.objects.filter(pk=discipline_id).first() if g.get("d") else standard[0][0]
        ctx.update(hide_seasons=True, standard=standard, indoor=indoor, champ_d=dsel,
                   data=s.championships(dsel.pk, sex, indoor) if dsel else None)
    elif tab == "alltime":
        codes = ALLTIME_M if sex == "M" else ALLTIME_F
        by_code = {x.code: x for x in Discipline.objects.filter(code__in=[c for c, _ in codes])}
        ctx.update(hide_seasons=True, standard=[(by_code[c], label) for c, label in codes if c in by_code])
        if g.get("d"):
            ctx.update(data=s.all_time(discipline_id, sex), discipline=Discipline.objects.get(pk=discipline_id))
        else:
            ctx.update(wa_list=s.all_time_wa(sex))
    elif tab == "juniors":
        ctx["data"] = s.juniors_to_seniors(seasons[0])
    elif tab == "talents":
        tg = g.get("tg") if g.get("tg") in dict(s.TALENT_GROUPS) else ""
        ctx.update(data=s.talents(season, group=tg), tg=tg, tgroups=s.TALENT_GROUPS)
    elif tab == "quality":
        ctx.update(data=s.anomalies(), hide_seasons=True)
    return render(request, "analytics/index.html", ctx)
