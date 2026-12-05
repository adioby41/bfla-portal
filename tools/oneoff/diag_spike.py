"""Только чтение: по минутам за 40 минут — онлайн (первое открытие) и сохранение забега; список медленных."""
DRY = True
from apps.analytics import speed
from apps.analytics.speed_views import _local

now = speed.now()
minute = int(now // 60)
mins = list(range(minute - 40, minute + 1))
hashes = speed.store().hashes_get([f"m:{m}" for m in mins])
G = ("lynx:online", "live:op_save_heat+hx", "lynx:online_event+hx", "lynx:online+hx")
for m, h in zip(mins, hashes):
    st = speed.merge([h])
    tot = speed.total(st)
    parts = []
    for g in G:
        s = st.get(g)
        if s and s.n:
            parts.append(f"{g}:n={s.n},avg={round(s.avg or 0)},p95={round(s.p95 or 0)}")
    print(f"MIN {_local(m*60, '%H:%M')} all={tot.n} avg={round(tot.avg or 0)} " + " ".join(parts))
for raw in speed.store().lists_get(["slow"])[0][:60]:
    print("SLOW", raw)
for g in ("live:op_save_heat+hx", "lynx:online"):
    for raw in speed.store().lists_get([f"last:{g}"])[0][:20]:
        print("LAST", g, raw)
