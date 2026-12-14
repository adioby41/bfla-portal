"""Только чтение: что грузит процессор 14.12 и почему вкладка «Результаты» соревнования ~2 с."""
DRY = True
import os, time, cProfile, pstats, io
from django.db import connection
from django.test.utils import CaptureQueriesContext

HZ = os.sysconf("SC_CLK_TCK")
def tot():
    v = list(map(int, open("/proc/stat").readline().split()[1:])); return sum(v), v[3] + v[4], v
def procs():
    out = {}
    for pid in os.listdir("/proc"):
        if pid.isdigit():
            try:
                cmd = open(f"/proc/{pid}/cmdline").read().replace("\0", " ")[:90]
                st = open(f"/proc/{pid}/stat").read().rsplit(")", 1)[1].split()
                out[pid] = (cmd, int(st[11]) + int(st[12]), int(st[19]))
            except Exception:
                pass
    return out
t0, i0, v0 = tot(); p0 = procs(); time.sleep(20); t1, i1, v1 = tot(); p1 = procs()
print("CPU cores", os.cpu_count(), "busy20s", round(100 * (1 - (i1 - i0) / (t1 - t0)), 1), "%",
      "steal%", round(100 * (v1[7] - v0[7]) / (t1 - t0), 1), "iowait%", round(100 * (v1[4] - v0[4]) / (t1 - t0), 1))
print("LOAD", open("/proc/loadavg").read().strip())
m = {l.split(":")[0]: int(l.split()[1]) // 1024 for l in open("/proc/meminfo")}
print("MEM MB total", m["MemTotal"], "avail", m["MemAvailable"], "swap", m["SwapTotal"], "swapfree", m["SwapFree"])
print("UPTIME h", round(float(open("/proc/uptime").read().split()[0]) / 3600, 1))
for pid, (cmd, ticks, _) in sorted(p1.items(), key=lambda kv: -(kv[1][1] - p0.get(kv[0], ("", kv[1][1]))[1])):
    if pid in p0:
        print("PROC", pid, cmd, "cores", round((ticks - p0[pid][1]) / HZ / 20, 2), "total_cpu_s", round(ticks / HZ))
try:
    print("CGROUP cpu.stat", open("/sys/fs/cgroup/cpu.stat").read().replace("\n", " "))
except Exception as e:
    print("cgroup", e)
with connection.cursor() as c:
    c.execute("""select pid, state, now()-query_start, left(regexp_replace(query, '\\s+', ' ', 'g'), 300)
                 from pg_stat_activity where state<>'idle' and pid<>pg_backend_pid() order by 3 desc nulls last""")
    for r in c.fetchall(): print("PGACT", r)
    c.execute("select coalesce(state,'-'), count(*) from pg_stat_activity group by 1"); print("PG states", c.fetchall())
    c.execute("select extname from pg_extension"); exts = [r[0] for r in c.fetchall()]; print("EXT", exts)
    if "pg_stat_statements" in exts:
        c.execute("""select calls, round(total_exec_time)::int, round(mean_exec_time)::int,
                     left(regexp_replace(query, '\\s+', ' ', 'g'), 250) from pg_stat_statements order by 2 desc limit 15""")
        for r in c.fetchall(): print("PGSTAT", r)
    c.execute("""select relname, seq_scan, seq_tup_read, idx_scan from pg_stat_user_tables order by seq_tup_read desc limit 12""")
    for r in c.fetchall(): print("SEQ", r)
from apps.analytics import speed
now = speed.now(); minute = int(now // 60)
for span in (60, 24 * 60):
    stats = speed.merge(speed.store().hashes_get([f"m:{x}" for x in range(minute - span, minute + 1)]))
    n = sum(s.n for s in stats.values()); err = sum(s.errors for s in stats.values())
    print(f"PAGES {span}min requests", n, "errors5xx", err)
    for g, s in sorted(stats.items(), key=lambda kv: -(kv[1].n * (kv[1].avg or 0)))[:12]:
        print(f"  {speed.label_of(g)} n={s.n} avg={round(s.avg or 0)}ms p95={round(s.p95 or 0)}ms sum={round(s.n*(s.avg or 0)/1000)}s")
for raw in speed.store().lists_get(["slow"])[0][:15]:
    print("SLOW", raw)
# Вкладка «Результаты» той же гонки, что и проверка бота: без кэша, по частям
from django.utils import timezone
from apps.competitions.models import Competition
from apps.competitions import views as cv
comp = Competition.objects.filter(published=True, start_date__lte=timezone.localdate()).order_by("-start_date", "-pk").first()
print("COMP", comp.pk, comp, comp.start_date, comp.end_date, "events", comp.events.count())
official = comp.events.select_related("discipline", "age_group").filter(results_official_at__isnull=False)
print("official", official.count(), "start_published", comp.start_published_at)
from apps.protocols.views import public_start_days
from apps.scoring.services import standings as ts
def timed(label, fn):
    with CaptureQueriesContext(connection) as q:
        t = time.perf_counter(); r = fn(); ms = (time.perf_counter() - t) * 1000
    print(f"PART {label}: {round(ms)} ms, {len(q)} queries"); return r
timed("public_start_days", lambda: public_start_days(comp))
heats = timed("competition_heats", lambda: ts.competition_heats(comp))
timed("overall_items all", lambda: {e.pk: ts.overall_items(e, heats.get(e.pk, [])) for e in official})
timed("_render_results total", lambda: cv._render_results(comp, official))
pr = cProfile.Profile(); pr.enable(); cv._render_results(comp, official); pr.disable()
s = io.StringIO(); pstats.Stats(pr, stream=s).sort_stats("cumulative").print_stats(35); print(s.getvalue()[:9000])
from django.core.cache import cache
keys = cache.keys("*results-tab*") if hasattr(cache, "keys") else []
print("cache keys", list(keys)[:10])
