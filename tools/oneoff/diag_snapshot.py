"""Только чтение: снимок нагрузки за ~30 секунд — процессор сервера и процессов сайта, частые запросы Postgres."""
DRY = True
import os
import re
import time
from collections import Counter

from django.db import connection

HZ = os.sysconf("SC_CLK_TCK")


def total():
    vals = list(map(int, open("/proc/stat").readline().split()[1:]))
    return sum(vals), vals[3] + vals[4]


def procs():
    out = {}
    for pid in os.listdir("/proc"):
        if pid.isdigit():
            try:
                cmd = open(f"/proc/{pid}/cmdline").read().replace("\0", " ")
                st = open(f"/proc/{pid}/stat").read().rsplit(")", 1)[1].split()
                port = re.search(r"-p (\d+)", cmd)
                name = f"daphne:{port.group(1)}" if "daphne" in cmd and port else cmd[:40]
                out[pid] = (name, int(st[11]) + int(st[12]), int(st[21]))
            except Exception:
                pass
    return out


t0, i0 = total()
p0 = procs()
seen, samples, active = Counter(), 0, 0
end = time.time() + 25
with connection.cursor() as c:
    while time.time() < end:
        c.execute("""select query from pg_stat_activity where datname=current_database() and state='active'
                     and pid<>pg_backend_pid()""")
        samples += 1
        for (q,) in c.fetchall():
            active += 1
            m = re.search(r'FROM "(\w+)"', q)
            seen[(m.group(1) if m else q[:40])] += 1
        time.sleep(0.25)
    c.execute("select count(*) from pg_stat_activity where datname=current_database()")
    conns = c.fetchone()[0]
t1, i1 = total()
p1 = procs()
dt = (t1 - t0) / os.cpu_count() / HZ
cpu = round(100 * (1 - (i1 - i0) / (t1 - t0)), 1)
load = open("/proc/loadavg").read().split()[:3]
mem = {l.split(":")[0]: int(l.split()[1]) for l in open("/proc/meminfo")}
site = []
for pid, (name, ticks, _) in sorted(p1.items(), key=lambda x: x[1][0]):
    if pid in p0 and name.startswith("daphne"):
        site.append(f"{name}={round((ticks - p0[pid][1]) / HZ / dt, 2)}")
print(f"SNAP cpu={cpu}% load={'/'.join(load)} mem_free={mem['MemAvailable']//1024}MB pg_conns={conns} "
      f"pg_busy={active}/{samples} site_cores: {' '.join(site)}")
print("SNAPQ " + "; ".join(f"{t}:{n}" for t, n in seen.most_common(6)))
