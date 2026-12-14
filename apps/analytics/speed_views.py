"""Страница «Скорость»: время ответа страниц портала и текущая нагрузка. Только администраторам и staff."""

import json
import os
import time
from datetime import datetime

from django.contrib.auth.decorators import login_required
from django.core.cache import cache
from django.core.exceptions import PermissionDenied
from django.db import connection
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import timezone

from apps.accounts.roles import is_federation_admin

from . import speed

PERIODS = {
    # код: (подпись, шаг в секундах, сколько шагов, префикс ключа)
    "hour": ("Последний час", 60, 60, "m"),
    "day": ("Сутки", 3600, 24, "h"),
    "week": ("Неделя", 3600, 24 * 7, "h"),
}
PROBE_COOLDOWN = 60
PROBE_KEY = "speed:probe"
PROBE_LOCK = "speed:probe-lock"


def _allowed(user) -> bool:
    return user.is_authenticated and (user.is_staff or is_federation_admin(user))


def _slots(period: str, now: float) -> tuple[list[int], str, int]:
    _, step, count, prefix = PERIODS[period]
    last = int(now // step)
    return list(range(last - count + 1, last + 1)), prefix, step


def _local(ts: float, fmt: str) -> str:
    return timezone.localtime(datetime.fromtimestamp(ts, tz=timezone.get_current_timezone())).strftime(fmt)


def _fmt_ms(value) -> str:
    return "—" if value is None else f"{value:.0f}"


def _row(group: str, stat: speed.Stat, last: list[dict]) -> dict:
    return {
        "group": group, "label": speed.label_of(group), "n": stat.n,
        "avg": stat.avg, "p50": stat.p50, "p95": stat.p95, "slow": stat.slow_share, "errors": stat.errors,
        "last": last, "last_at": _local(last[0]["t"], "%H:%M:%S") if last else "",
        "level": _level(stat.p95),
    }


def _level(p95) -> str:
    """Оценка для цветной метки: до 0,3 с быстро, до 1 с терпимо, дольше медленно."""
    if p95 is None:
        return ""
    return "ok" if p95 <= 300 else ("warn" if p95 <= 1000 else "bad")


def _db_connections() -> int | None:
    if connection.vendor != "postgresql":
        return None
    with connection.cursor() as cur:
        cur.execute("SELECT count(*) FROM pg_stat_activity WHERE datname = current_database()")
        return cur.fetchone()[0]


def _load_now(st, now: float) -> dict:
    minutes = [int(now // 60) - i for i in range(5)]
    hashes = st.hashes_get([f"m:{m}" for m in minutes])
    per_min = [speed.total(speed.merge([h])).n for h in hashes]
    # текущая минута неполная: делим на прошедшие в ней секунды
    in_this = max(now % 60, 1)
    try:
        load = os.getloadavg()
    except OSError:
        load = None
    try:
        db = _db_connections()
    except Exception:
        db = None
    return {
        "inflight": max(speed.inflight() - 1, 0),  # сама эта страница не в счёт
        "rpm_now": per_min[0], "rps_now": per_min[0] / in_this,
        "rps_5": sum(per_min) / (240 + in_this), "rpm_5": per_min,
        "loadavg": load, "cpus": os.cpu_count(), "db": db,
    }


def _context(request):
    period = request.GET.get("period", "hour")
    if period not in PERIODS:
        period = "hour"
    page = request.GET.get("page", "")
    now = speed.now()
    st = speed.store()
    slots, prefix, step = _slots(period, now)
    hashes = st.hashes_get([f"{prefix}:{s}" for s in slots])
    stats = speed.merge(hashes)
    ordered = speed.ordered(stats)
    lasts = st.lists_get([f"last:{g}" for g, _ in ordered] + ["slow"])
    slow = [json.loads(x) for x in lasts.pop()]
    rows = [_row(g, s, [json.loads(x) for x in lst]) for (g, s), lst in zip(ordered, lasts)]
    for item in slow:
        item["at"] = _local(item["t"], "%d.%m %H:%M:%S")
        item["label"] = speed.label_of(item.get("g", ""))

    # Динамика: по каждому шагу среднее, медиана, 95% и число запросов (вся выборка или одна страница)
    fmt = "%H:%M" if period != "week" else "%d.%m %H:00"
    chart = {"labels": [], "avg": [], "p50": [], "p95": [], "n": []}
    for slot, raw in zip(slots, hashes):
        per = speed.merge([raw])
        s = per.get(page, speed.Stat()) if page else speed.total(per)
        chart["labels"].append(_local(slot * step, fmt))
        chart["avg"].append(round(s.avg) if s.avg is not None else None)
        chart["p50"].append(round(s.p50) if s.p50 is not None else None)
        chart["p95"].append(round(s.p95) if s.p95 is not None else None)
        chart["n"].append(s.n)

    all_stat = speed.total(stats)
    probe = cache.get(PROBE_KEY)
    return {
        "period": period, "periods": [(k, v[0]) for k, v in PERIODS.items()], "page": page,
        "page_label": speed.label_of(page) if page else "Все страницы",
        "rows": rows, "all": _row("", all_stat, []), "slow": slow, "chart": chart,
        "load": _load_now(st, now), "probe": probe, "updated": _local(now, "%H:%M:%S"),
        "slow_ms": speed.SLOW_MS, "verdict": _verdict(),
    }


def _verdict():
    from . import health

    try:
        return health.current()
    except Exception:  # noqa: BLE001
        return None


@login_required
def speed_page(request):
    if not _allowed(request.user):
        raise PermissionDenied("Скорость страниц видят администраторы")
    if request.method == "POST":
        _probe(request)
        return redirect(f"{reverse('analytics:speed')}?{request.GET.urlencode()}")
    ctx = _context(request)
    template = "analytics/_speed_body.html" if request.headers.get("HX-Request") else "analytics/speed.html"
    return render(request, template, ctx)


# ---------- «Проверить сейчас» ----------

def probe_urls() -> list[tuple[str, str, dict]]:
    """Основные страницы для разовой проверки: (подпись, адрес, заголовки)."""
    from apps.accounts.context_processors import online_now
    from apps.athletes.models import Athlete
    from apps.competitions.models import Competition

    urls = [("Главная", reverse("competitions:home"), {})]
    today = timezone.localdate()
    comp = (Competition.objects.filter(published=True, is_test=False, start_date__lte=today).order_by("-start_date", "-pk").first())
    if comp:
        detail = reverse("competitions:detail", args=[comp.pk])
        urls += [("Соревнование", detail, {}), ("Соревнование · Результаты", f"{detail}?tab=results", {})]
    for c in online_now()[:1]:
        urls.append(("Онлайн", reverse("lynx:online", args=[c.pk]), {}))
    registry = reverse("athletes:registry")
    urls += [("Спортсмены", registry, {}), ("Спортсмены · поиск", f"{registry}?q=Иван", {"HX-Request": "true"})]
    athlete = Athlete.objects.filter(personalbests__isnull=False).order_by("-pk").values_list("pk", flat=True).first()
    if athlete:
        urls.append(("Карточка спортсмена", reverse("athletes:detail", args=[athlete]), {}))
    urls.append(("Рекорды", reverse("athletes:records"), {}))
    return urls


def _probe(request):
    run_probe(request.get_host(), request.is_secure())


def run_probe(host: str, secure: bool = True) -> dict | None:
    """По очереди открывает основные страницы внутри процесса, как гость, и меряет время.
    Не чаще раза в минуту на весь сайт, по одному запросу за раз: нагрузка как от одного посетителя.
    None — проверка уже была меньше минуты назад (её итог в cache[PROBE_KEY])."""
    from django.test import Client

    if not cache.add(PROBE_LOCK, 1, PROBE_COOLDOWN):
        return None
    client = Client(HTTP_HOST=host, HTTP_X_SPEED_PROBE="1")
    results = []
    for label, url, headers in probe_urls():
        started = time.perf_counter()
        try:
            status = client.get(url, headers=headers, secure=secure).status_code
        except Exception as exc:  # страница упала: показываем, а не роняем проверку
            status = f"ошибка: {type(exc).__name__}"
        ms = (time.perf_counter() - started) * 1000
        results.append({"label": label, "url": url, "ms": ms, "status": status, "level": _level(ms)})
    probe = {"at": _local(speed.now(), "%d.%m %H:%M:%S"), "rows": results}
    cache.set(PROBE_KEY, probe, 24 * 3600)
    return probe
