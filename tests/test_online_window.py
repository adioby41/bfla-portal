"""Кнопка «Онлайн» по расписанию: за 30 минут до первого вида дня и до 5 минут после последнего."""

from datetime import datetime, time, timedelta

from django.core.cache import cache
from django.urls import reverse
from django.utils import timezone

from apps.competitions.services import online_window as ow
from tests.test_start_lists import comp  # noqa: F401


def at(h, m=0):
    return timezone.make_aware(datetime(2026, 12, 5, h, m))


def test_day_window():
    spans = [(at(10), at(10, 40)), (at(12), at(13, 15)), (at(11), at(11, 30))]
    win = ow.day_window(spans)
    assert win == (at(9, 30), at(13, 20))
    assert not ow.is_open(win, at(9, 29)) and ow.is_open(win, at(9, 30)) and ow.is_open(win, at(13, 20))
    assert not ow.is_open(win, at(13, 21))
    assert ow.day_window(spans, at(14))[1] == at(14, 5)            # Lynx ещё шлёт результаты: день затянулся
    assert ow.day_window(spans, at(17))[1] == at(13, 20)           # поздняя правка вечером день не продлевает
    assert ow.day_window(spans, at(12))[1] == at(13, 20)
    assert ow.day_window([]) is None and ow.is_open(None, at(3))   # без расписания весь день, как раньше


def test_header_button_follows_schedule(db, client, comp, monkeypatch):
    today = timezone.localdate()
    now = timezone.make_aware(datetime.combine(today, time(11, 0)))
    comp.published, comp.start_published_at = True, now
    comp.start_date, comp.end_date = today, today + timedelta(days=1)
    comp.save()
    run = comp.events.get(discipline__code="run-60")
    run.start_at = now + timedelta(minutes=40)
    run.save()
    comp.events.exclude(pk=run.pk).update(start_at=None)
    detail = reverse("competitions:detail", args=[comp.pk])

    def shown(minutes):
        cache.clear()
        monkeypatch.setattr(timezone, "now", lambda: now + timedelta(minutes=minutes))
        return "nav-live" in client.get("/").content.decode(), "tab-live" in client.get(detail).content.decode()

    assert shown(0) == (False, True)           # до старта 40 минут: в шапке нет, вкладка весь день
    assert shown(15) == (True, True)            # осталось 25 минут
    end = ow.window_for(comp, today)[1]
    minutes = (end - now).total_seconds() / 60
    assert shown(minutes) == (True, True)      # 5 минут после конца вида ещё горит
    assert shown(minutes + 1) == (False, True)


def test_last_day_finished_after_program(db, comp):
    """Рождественские старты 21.12: программа закончилась, а в списке соревнований до полуночи висело «Идёт»."""
    today = timezone.localdate()
    now = timezone.make_aware(datetime.combine(today, time(11, 0)))
    comp.start_date = comp.end_date = today
    comp.save()
    run = comp.events.get(discipline__code="run-60")
    run.start_at = now
    run.save()
    comp.events.exclude(pk=run.pk).update(start_at=None)
    cache.clear()
    end = ow.window_for(comp, today)[1]
    assert comp.status(now) == "running" and comp.status(end) == "running"
    assert comp.status(end + timedelta(minutes=1)) == "finished"
    from apps.lynx.models import LiveRun

    run_live = LiveRun.objects.create(competition=comp, event_no=1, round=1, heat=1, finished=True, rows=[])
    LiveRun.objects.filter(pk=run_live.pk).update(updated_at=end + timedelta(minutes=5))   # Lynx ещё присылал данные
    assert comp.status(end + timedelta(minutes=10)) == "running"
    assert comp.status(end + timedelta(minutes=21)) == "finished"                         # 15 минут тишины
    comp.end_date = today + timedelta(days=1)                       # не последний день: идёт
    assert comp.status(end + timedelta(minutes=1)) == "running"
    comp.end_date = today
    comp.events.update(start_at=None)                               # без расписания: до полуночи, как раньше
    cache.clear()
    assert comp.status(end + timedelta(minutes=1)) == "running"
