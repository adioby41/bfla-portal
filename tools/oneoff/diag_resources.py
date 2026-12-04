"""Только чтение: ресурсы сервера (из контейнера web) и активность Postgres."""
DRY = True
import os
from django.db import connection

print("CPU", os.cpu_count())
print("LOAD", open("/proc/loadavg").read().strip())
mem = {l.split(":")[0]: l.split(":")[1].strip() for l in open("/proc/meminfo")}
print("MEM", {k: mem.get(k) for k in ("MemTotal", "MemAvailable", "SwapTotal", "SwapFree")})
print("UPTIME", open("/proc/uptime").read().split()[0])
st = os.statvfs("/")
print("DISK free GB", round(st.f_bavail * st.f_frsize / 1e9, 1), "of", round(st.f_blocks * st.f_frsize / 1e9, 1))
for pid in sorted(p for p in os.listdir("/proc") if p.isdigit()):
    try:
        cmd = open(f"/proc/{pid}/cmdline").read().replace("\0", " ")[:120]
        stat = open(f"/proc/{pid}/status").read()
        rss = [l for l in stat.splitlines() if l.startswith(("VmRSS", "Threads"))]
        print("PROC", pid, cmd, rss)
    except Exception:
        pass
with connection.cursor() as c:
    c.execute("show max_connections"); print("PG max_connections", c.fetchone())
    c.execute("select state, count(*) from pg_stat_activity group by state"); print("PG states", c.fetchall())
    c.execute("""select pid, state, wait_event_type, wait_event, now()-xact_start, now()-query_start,
                 pg_blocking_pids(pid), left(regexp_replace(query, '\\s+', ' ', 'g'), 200)
                 from pg_stat_activity where datname=current_database() and pid<>pg_backend_pid()
                   and state <> 'idle' order by xact_start nulls last""")
    for r in c.fetchall():
        print("PG ACT", r)
try:
    from django.core.cache import cache
    keys = cache.keys("*speed*") if hasattr(cache, "keys") else []
    print("SPEED keys", keys[:20])
except Exception as e:
    print("speed", e)
