"""Только чтение: какие страницы за последние 15 минут заняли больше всего времени сервера (счётчики SpeedMiddleware)."""
DRY = True
from apps.analytics import speed

now = speed.now()
minute = int(now // 60)
keys = [f"m:{m}" for m in range(minute - 15, minute + 1)]
stats = speed.merge(speed.store().hashes_get(keys))
rows = sorted(stats.items(), key=lambda kv: -kv[1].ms)
tot = sum(s.ms for s in stats.values()) or 1
print("PAGES total requests", sum(s.n for s in stats.values()), "server seconds", round(tot / 1000))
for group, s in rows[:15]:
    print(f"PAGE {speed.label_of(group)} [{group}] n={s.n} total={round(s.ms/1000)}s share={round(100*s.ms/tot)}% "
          f"avg={round(s.avg or 0)}ms p95={round(s.p95 or 0)}ms err={s.errors}")
