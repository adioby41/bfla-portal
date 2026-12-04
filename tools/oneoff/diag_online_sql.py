"""Только чтение: какие SQL-запросы делает онлайн (общая страница и страница вида) на боевых данных и сколько они длятся.
Всё в транзакции с откатом."""
DRY = True
import re
import time
from collections import defaultdict

from django.contrib.auth.models import AnonymousUser
from django.contrib.sessions.backends.db import SessionStore
from django.db import connection, transaction
from django.test import RequestFactory
from django.test.utils import CaptureQueriesContext

from apps.competitions.models import Competition
from apps.lynx import views

COMP = 6
rf = RequestFactory()


def req(path, hx=False):
    r = rf.get(path, HTTP_HX_REQUEST="true", HTTP_HOST="portal.bfla.eu") if hx else rf.get(path, HTTP_HOST="portal.bfla.eu")
    r.user = AnonymousUser()
    r.session = SessionStore()
    r.COOKIES = {}
    return r


def run(name, fn):
    with CaptureQueriesContext(connection) as ctx:
        t = time.perf_counter()
        resp = fn()
        if hasattr(resp, "render"):
            resp.render()
        total = time.perf_counter() - t
    by = defaultdict(lambda: [0, 0.0])
    for q in ctx.captured_queries:
        sql = q["sql"]
        m = re.search(r'FROM "(\w+)"', sql)
        k = m.group(1) if m else sql[:40]
        by[k][0] += 1
        by[k][1] += float(q["time"])
    print(f"VIEW {name}: {len(ctx.captured_queries)} queries, sql {sum(float(q['time']) for q in ctx.captured_queries):.2f}s, total {total:.2f}s")
    for k, (n, s) in sorted(by.items(), key=lambda kv: -kv[1][1])[:10]:
        print(f"  T {k}: n={n} {s:.3f}s")
    slow = sorted(ctx.captured_queries, key=lambda q: -float(q["time"]))[:4]
    for q in slow:
        print(f"  SLOWQ {q['time']}s {re.sub(r'\s+', ' ', q['sql'])[:700]}")


with transaction.atomic():
    comp = Competition.objects.get(pk=COMP)
    run("online full", lambda: views.online(req(f"/competitions/{COMP}/online/"), COMP))
    run("online hx", lambda: views.online(req(f"/competitions/{COMP}/online/", True), COMP))
    run("online schedule", lambda: views.online(req(f"/competitions/{COMP}/online/?part=schedule", True), COMP))
    ev = (comp.events.filter(heats__entries__result_value__isnull=False).order_by("-heats__entries__updated_at").first()
          or comp.events.first())
    run(f"event {ev.pk} hx", lambda: views.online_event(req(f"/competitions/{COMP}/online/event/{ev.pk}/", True), COMP, ev.pk))
    transaction.set_rollback(True)
