"""Только чтение: сколько процессора за 10 секунд съели процессы сайта (daphne) и весь сервер."""
DRY = True
import os
import time

HZ = os.sysconf("SC_CLK_TCK")


def total():
    parts = open("/proc/stat").readline().split()[1:]
    vals = list(map(int, parts))
    return sum(vals), vals[3] + vals[4]          # всё, простой (idle + iowait)


def procs():
    out = {}
    for pid in os.listdir("/proc"):
        if not pid.isdigit():
            continue
        try:
            cmd = open(f"/proc/{pid}/cmdline").read().replace("\0", " ")[:80]
            st = open(f"/proc/{pid}/stat").read().rsplit(")", 1)[1].split()
            out[pid] = (cmd, int(st[11]) + int(st[12]))
        except Exception:
            pass
    return out


t0, i0 = total()
p0 = procs()
time.sleep(10)
t1, i1 = total()
p1 = procs()
cores = os.cpu_count()
print("SERVER busy %", round(100 * (1 - (i1 - i0) / (t1 - t0)), 1), "of", cores, "cores")
for pid, (cmd, ticks) in p1.items():
    if pid in p0:
        used = (ticks - p0[pid][1]) / HZ / 10
        print("PROC", pid, cmd, "cores used:", round(used, 2))
