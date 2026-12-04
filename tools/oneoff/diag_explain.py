"""Только чтение: планы запросов реестра спортсменов и карточки (EXPLAIN ANALYZE выполняет только SELECT)."""
DRY = True
from datetime import timedelta

from django.db import connection
from django.db.models import Exists, OuterRef
from django.utils import timezone

from apps.athletes.models import Athlete, ProtocolResult

recent = ProtocolResult.objects.filter(athlete=OuterRef("pk"), date__gte=timezone.localdate() - timedelta(days=730))
qs = Athlete.objects.annotate(current=Exists(recent.filter(athlete__left_on__isnull=True)))
for name, q in [("registry count", qs.filter(current=True)), ("registry page", qs.order_by("last_name")[:50])]:
    sql, params = (q.query.sql_with_params() if name != "registry count" else
                   q.values("pk").query.sql_with_params())
    if name == "registry count":
        sql = f"SELECT count(*) FROM ({sql}) s"
    with connection.cursor() as c:
        c.execute("EXPLAIN (ANALYZE, BUFFERS) " + sql, params)
        print("PLAN", name)
        for (line,) in c.fetchall():
            print("PLAN   ", line)
with connection.cursor() as c:
    c.execute("""select indexname, indexdef from pg_indexes where tablename='athletes_protocolresult'""")
    for r in c.fetchall():
        print("IDX", r)
