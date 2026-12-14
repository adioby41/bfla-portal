"""Пересчитать аналитику заранее: ночью и после загрузки протоколов. Тогда вкладки открываются из кеша мгновенно
и днём, во время соревнований, сайт её не считает."""

import time

from django.core.management.base import BaseCommand
from django.utils import timezone

from apps.analytics import services as s


def warm(log=print) -> dict:
    """Итоги вкладок с настройками по умолчанию для двух последних сезонов. Ошибка одной вкладки не мешает остальным.
    Аргументы — точно как во вьюхе analytics (ключ кеша строится по ним)."""
    from django.core.cache import cache

    from apps.competitions.models import Discipline

    seasons = s.seasons() or [timezone.localdate().year]
    last = seasons[0]
    jobs = [("overview", s.overview, ()), ("standards", s.standards, ()), ("control", s.control, (last,)),
            ("juniors", s.juniors_to_seniors, (last,)), ("anomalies", s.anomalies, ()),
            ("regions_years", s.regions_by_year, (None,)), ("ranks_years", s.ranks_by_year, (None,))]
    for sex in ("M", "F"):
        jobs.append((f"all_time_wa {sex}", s.all_time_wa, (sex,)))
    for cat in ("RB", "U23", "U20", "U18"):
        jobs.append((f"record_hunt {cat}", s.record_hunt, (last, cat)))
    run100 = Discipline.objects.filter(code="run-100").values_list("pk", flat=True).first()
    for season in seasons[:2]:
        jobs += [(f"pulse {season}", s.pulse, (season, "", None)), (f"reserve {season}", s.reserve, (season, last)),
                 (f"regions {season}", s.regions, (season, None)), (f"talents {season}", s.talents, (season,), {"group": ""}),
                 (f"coaches {season}", s.coaches_and_schools, (season, "coach")),
                 (f"schools {season}", s.coaches_and_schools, (season, "school")),
                 (f"calendar {season}", s.form_calendar, (season, "", "")),
                 (f"competitions {season}", s.competitions, (season, "", "")),
                 (f"rank_audit {season}", s.rank_audit, (season, "КМС")),
                 (f"age {season}", s.age_pyramid, (season, None))]
        for by in ("region", "school", "coach"):
            jobs.append((f"ranks {by} {season}", s.ranks_summary, (season, by)))
        for sex in ("M", "F"):
            jobs.append((f"depth {sex} {season}", s.depth, (season, sex, "SEN")))
            jobs.append((f"top_wa {sex} {season}", s.top_wa, (season, sex, True)))
            if run100:
                jobs.append((f"leaders 100м {sex} {season}", s.leaders, (season, run100, sex, "", None),
                             {"hand": False, "implement": ""}))
        if season - 1 in seasons:
            jobs.append((f"dropout {season}", s.dropout, (season,)))
    # подраздел «Прогресс и отбор»
    from apps.analytics import progress as pg

    jobs += [("progress data", pg.data_readiness, ()), ("progress signals", pg.signals, (last,)),
             ("progress rae", pg.relative_age, (last,))]
    for by in ("region", "school", "coach"):
        jobs.append((f"progress orgs {by}", pg.organizations, (last, by, "top")))
    from apps.analytics import forecast as fc

    jobs.append(("forecast", fc.forecast, (fc.default_target(),)))
    from apps.analytics import olympics as ol
    from apps.analytics import qualify as qu

    jobs.append(("olympics", ol.olympics, ()))
    for target in qu.TARGETS:
        jobs.append((f"qualify {target}", qu.qualify, (target,)))
    from apps.analytics import champ_forecast as cf

    jobs.append(("champ forecast accuracy", lambda: cf.accuracy(cf.target_year(cf.champ_years(), timezone.localdate())), ()))
    from apps.athletes.services import veterans as vet

    jobs.append(("veterans", vet.warm, ()))         # раздел «Спортсмены → Ветераны»
    from apps.competitions.views import warm_results_tabs

    jobs.append(("results tabs", warm_results_tabs, ()))  # вкладка «Результаты» недавних соревнований
    took, failed = {}, []
    for job in jobs:
        name, fn, args = job[:3]
        kwargs = job[3] if len(job) > 3 else {}
        start = time.monotonic()
        try:
            fn(*args, **kwargs)
        except Exception as exc:  # noqa: BLE001
            failed.append(f"{name}: {exc}")
        took[name] = round(time.monotonic() - start, 1)
        log(f"  {name}: {took[name]} с")
    cache.set(s.BUILT_KEY, timezone.now().isoformat(), None)
    return {"took": took, "failed": failed}


class Command(BaseCommand):
    help = "Пересчитать аналитику заранее (ночью и после загрузки протоколов)"

    def add_arguments(self, parser):
        parser.add_argument("--bump", action="store_true", help="сначала сбросить старые итоги (новые данные)")

    def handle(self, *args, bump=False, **options):
        if bump:
            s.bump_version()
        start = time.monotonic()
        report = warm(self.stdout.write)
        self.stdout.write(f"готово за {time.monotonic() - start:.0f} с, вкладок {len(report['took'])}")
        for line in report["failed"]:
            self.stdout.write(f"ОШИБКА {line}")
