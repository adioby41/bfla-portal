"""Только чтение: здоровье сервера 13.12 перед стартом голосования (ресурсы, Postgres, страницы, ответы сайтов)."""
DRY = True
import os, time, socket, ssl, urllib.request, urllib.error
from django.db import connection

def tot():
    v = list(map(int, open("/proc/stat").readline().split()[1:])); return sum(v), v[3] + v[4]
t0, i0 = tot(); time.sleep(10); t1, i1 = tot()
print("CPU cores", os.cpu_count(), "busy10s", round(100 * (1 - (i1 - i0) / (t1 - t0)), 1), "%")
print("LOAD", open("/proc/loadavg").read().strip())
m = {l.split(":")[0]: int(l.split()[1]) // 1024 for l in open("/proc/meminfo")}
print("MEM MB total", m["MemTotal"], "avail", m["MemAvailable"], "swap", m["SwapTotal"], "swapfree", m["SwapFree"])
print("UPTIME h", round(float(open("/proc/uptime").read().split()[0]) / 3600, 1))
st = os.statvfs("/")
print("DISK free GB", round(st.f_bavail * st.f_frsize / 1e9, 1), "of", round(st.f_blocks * st.f_frsize / 1e9, 1))
with connection.cursor() as c:
    c.execute("show max_connections"); print("PG max", c.fetchone()[0])
    c.execute("select coalesce(state,'-'), count(*) from pg_stat_activity group by 1"); print("PG states", c.fetchall())
    c.execute("select pg_size_pretty(pg_database_size(current_database()))"); print("PG size", c.fetchone()[0])
    c.execute("""select count(*) from pg_stat_activity where state<>'idle' and now()-query_start > interval '30 seconds'
                 and pid<>pg_backend_pid()"""); print("PG long>30s", c.fetchone()[0])
try:
    from apps.analytics import speed
    now = speed.now(); minute = int(now // 60)
    stats = speed.merge(speed.store().hashes_get([f"m:{x}" for x in range(minute - 60, minute + 1)]))
    n = sum(s.n for s in stats.values()); err = sum(s.errors for s in stats.values())
    print("PAGES 60min requests", n, "errors5xx", err)
    for g, s in sorted(stats.items(), key=lambda kv: -kv[1].ms)[:8]:
        print(f"PAGE {speed.label_of(g)} n={s.n} avg={round(s.avg or 0)}ms p95={round(s.p95 or 0)}ms err={s.errors}")
    for raw in speed.store().lists_get(["slow"])[0][:10]:
        print("SLOW", raw)
except Exception as e:
    print("speed err", e)
def get(url):
    t = time.time()
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "bfla-health"})
        r = urllib.request.urlopen(req, timeout=15, context=ssl.create_default_context())
        body = r.read(); print("HTTP", url, r.status, len(body), "bytes", round(time.time() - t, 2), "s")
    except urllib.error.HTTPError as e:
        print("HTTP", url, e.code, round(time.time() - t, 2), "s")
    except Exception as e:
        print("HTTP", url, "FAIL", type(e).__name__, e, round(time.time() - t, 2), "s")
for u in ("https://portal.bfla.eu/", "https://portal.bfla.eu/competitions/", "https://vote.bfla.eu/",
          "https://vote.bfla.eu/nominations.json", "http://vote-api:8091/api/ping-404"):
    get(u)
for h in ("vote-api", "life", "redis", "db", "limiter", "lynx-listener", "caddy"):
    try:
        print("DNS", h, socket.gethostbyname(h))
    except Exception as e:
        print("DNS", h, "нет", e)
