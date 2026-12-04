"""Только чтение: 90 секунд раз в 0,3 с смотрим, какие запросы сейчас выполняются в Postgres, и считаем самые частые."""
DRY = True
import re
import time
from collections import Counter

from django.db import connection

seen = Counter()
waits = Counter()
samples = 0
with connection.cursor() as c:
    c.execute("select count(*) from pg_extension where extname='pg_stat_statements'")
    print("pg_stat_statements:", c.fetchone()[0])
    end = time.time() + 90
    while time.time() < end:
        c.execute("""select query, coalesce(wait_event_type,'') || ':' || coalesce(wait_event,'')
                     from pg_stat_activity where datname=current_database() and state='active' and pid<>pg_backend_pid()""")
        samples += 1
        for q, w in c.fetchall():
            q = re.sub(r"\s+", " ", q)
            q = re.sub(r"'[^']*'", "?", q)
            q = re.sub(r"\b\d+\b", "N", q)
            q = re.sub(r"IN \([^)]*\)", "IN (...)", q)
            seen[q[:400]] += 1
            waits[w] += 1
        time.sleep(0.3)
    print("SAMPLES", samples)
    print("WAITS", waits.most_common(8))
    for q, n in seen.most_common(15):
        print("TOP", n, q)
    c.execute("""select relname, seq_scan, seq_tup_read, idx_scan, n_live_tup from pg_stat_user_tables
                 order by seq_tup_read desc limit 12""")
    for r in c.fetchall():
        print("SEQ", r)
