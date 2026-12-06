"""Проверка выкладки 05.12.2026 (PR 115–125) на рабочем сервере. Только чтение: всё внутри транзакции,
которая в конце откатывается. Открывает страницы тестовым клиентом Django и печатает коды ответов,
время и признаки правок. ФИО не печатает, только номера записей."""

DRY = True

import time
import traceback
from datetime import date, datetime, timedelta

from django.conf import settings
from django.contrib.auth import get_user_model
from django.db import connection, transaction
from django.db.migrations.executor import MigrationExecutor
from django.test import Client
from django.utils import timezone

from apps.competitions.models import Competition

HOST = next((h for h in settings.ALLOWED_HOSTS if "bfla" in h), settings.ALLOWED_HOSTS[0]).lstrip(".")
problems = []


def bad(msg):
    problems.append(msg)
    print("  !!", msg)


def get(client, url, expect=200, must=(), must_not=()):
    t = time.monotonic()
    try:
        r = client.get(url, secure=True, HTTP_HOST=HOST)
    except Exception as exc:  # noqa: BLE001
        bad(f"{url}: исключение {type(exc).__name__}: {exc}")
        traceback.print_exc()
        return None
    ms = (time.monotonic() - t) * 1000
    body = r.content.decode("utf-8", "replace") if r.get("Content-Type", "").startswith("text") else ""
    print(f"  {r.status_code} {ms:6.0f} мс  {url}")
    if r.status_code not in (expect if isinstance(expect, tuple) else (expect,)):
        bad(f"{url}: код {r.status_code}, ждали {expect}")
    for m in must:
        if m not in body:
            bad(f"{url}: нет «{m}»")
    for m in must_not:
        if m in body:
            bad(f"{url}: есть «{m}»")
    return body


class Rollback(Exception):
    pass


try:
    with transaction.atomic():
        print("== Миграции")
        ex = MigrationExecutor(connection)
        plan = ex.migration_plan(ex.loader.graph.leaf_nodes())
        print("  не применены:", [f"{m.app_label}.{m.name}" for m, _ in plan] or "нет")
        if plan:
            bad("есть неприменённые миграции")

        print("== Планировщик (PR 121)")
        from apps.jobs.models import JobRun, OutboxEmail

        last = JobRun.objects.order_by("-started_at").first()
        print("  запусков всего:", JobRun.objects.count(), "последний:", last and last.started_at, last and last.ok, last and last.note)
        if not last or last.started_at < timezone.now() - timedelta(minutes=30):
            bad("планировщик не запускался последние 30 минут (контейнер scheduler?)")
        print("  писем в очереди: всего", OutboxEmail.objects.count(),
              "не отправлено", OutboxEmail.objects.filter(sent_at__isnull=True).count(),
              "сдались", OutboxEmail.objects.filter(failed=True).count())

        print("== Роли и вход по коду (PR 121)")
        from apps.accounts.models import RoleGrant

        print("  RoleGrant:", RoleGrant.objects.count(), "активных:",
              RoleGrant.objects.filter(valid_to__isnull=True).count())
        print("  TWO_FACTOR_ENFORCE:", getattr(settings, "TWO_FACTOR_ENFORCE", None))

        print("== Бот (PR 124, 125)")
        print("  токен бота задан:", bool(settings.TELEGRAM_BOT_TOKEN), "ключи hoster заданы:",
              bool(settings.HOSTER_ACCESS_KEY and settings.HOSTER_SECRET_KEY), "VM:", settings.HOSTER_VM_NAME)
        from apps.analytics import health, hoster, telegram_bot  # noqa: F401 модули импортируются

        comp = (Competition.objects.filter(name__icontains="Карбышев").order_by("-pk").first()
                or Competition.objects.filter(events__results_official_at__isnull=False).order_by("-pk").first())
        print("== Соревнование:", comp and comp.pk, comp and comp.start_date, comp and comp.end_date)

        print("== Кнопка «Онлайн» (PR 118)")
        from apps.accounts.context_processors import online_now
        from apps.competitions.services import online_window

        print("  сейчас в шапке:", [c.pk for c in online_now()])
        if comp:
            for d in (date(2026, 12, 4), date(2026, 12, 5)):
                print(f"  окно {d}:", online_window.window_for(comp, d))

        anon = Client()
        print("== Публичные страницы")
        get(anon, "/")
        get(anon, "/?tab=past")
        get(anon, "/records/")
        get(anon, "/athletes/")
        get(anon, "/robots.txt")
        if comp:
            get(anon, f"/competitions/{comp.pk}/")
            get(anon, f"/competitions/{comp.pk}/timetable/", expect=(200, 302))
            get(anon, f"/competitions/{comp.pk}/online/")
            get(anon, f"/competitions/{comp.pk}/?tab=start")

            print("== Итоговые результаты (PR 117)")
            from apps.competitions.views import _render_results
            from apps.scoring.services import standings

            official = comp.events.filter(results_official_at__isnull=False)
            print("  утверждённых видов:", official.count(), "из", comp.events.count())
            html = _render_results(comp, official)
            print("  размер вкладки, КБ:", len(html) // 1024, "таблиц с ветром:", html.count(">Ветер<"))
            gaps = 0
            for ev in official:
                rows = [i for i in standings.overall_items(ev) if i.result]
                places = [i.place for i in rows if i.place]
                if places and sorted(places) != places:
                    gaps += 1
                    bad(f"вид {ev.pk}: места не по порядку")
                if rows and not places:
                    bad(f"вид {ev.pk}: результаты без мест")
            body = get(anon, f"/competitions/{comp.pk}/?tab=results", must=("Место",))

            print("== Онлайн вида (PR 119) и протоколы")
            for ev in official.order_by("pk")[:200:20]:
                get(anon, f"/competitions/{comp.pk}/online/event/{ev.pk}/")

            print("== Профили и ЛР/СБ (PR 120, 122)")
            from apps.athletes.models import ProtocolResult
            from apps.athletes.services import records

            n = ProtocolResult.objects.filter(source__startswith="portal:").count()
            print("  строк результатов портала в профилях:", n)
            if not n:
                bad("в профилях нет результатов соревнований портала")
            ids = list(ProtocolResult.objects.filter(source__startswith=f"portal:{comp.pk}:")
                       .values_list("athlete_id", flat=True).distinct()[:300:30])
            for aid in ids:
                get(anon, f"/athletes/{aid}/", must=(comp.name[:20],))
            checked = 0
            for ev in official:
                aids = [a for a in ev.heats.values_list("entries__athlete_id", flat=True) if a]
                if not aids:
                    continue
                try:
                    records.athlete_bests(ev, aids)
                    checked += 1
                except Exception as exc:  # noqa: BLE001
                    bad(f"ЛР/СБ вида {ev.pk}: {type(exc).__name__}: {exc}")
            print("  ЛР/СБ посчитаны без ошибок для видов:", checked)

        print("== Страницы с входом (суперпользователь)")
        admin = get_user_model().objects.filter(is_superuser=True, is_active=True).order_by("pk").first()
        if admin:
            c = Client()
            c.force_login(admin)
            get(c, "/manage/")
            get(c, "/federation/people/")
            get(c, "/federation/roles/")
            get(c, "/2fa/")
            get(c, "/analytics/")
            if comp:
                get(c, f"/manage/{comp.pk}/operators/")
                get(c, f"/competitions/{comp.pk}/results/")
                get(c, f"/competitions/{comp.pk}/start/")
                get(c, f"/competitions/{comp.pk}/?tab=results")
                for ev in comp.events.filter(results_official_at__isnull=False).order_by("pk")[:200:20]:
                    get(c, f"/results/event/{ev.pk}/")
                    get(c, f"/start/event/{ev.pk}/")
                    get(c, f"/op/{comp.pk}/event/{ev.pk}/final/", expect=(200, 302, 403, 404))
        raise Rollback
except Rollback:
    print("Откат: база не изменена")
except Exception:
    traceback.print_exc()
    problems.append("скрипт упал")

print("\nИТОГ:", "замечаний нет" if not problems else f"{len(problems)} замечаний")
for p in problems:
    print(" -", p)
