"""Только чтение: состояние сервера сейчас и часовая статистика страниц за 05.12 и 06.12 (счётчики скорости)."""

DRY = True

import os
import time
from datetime import datetime
from zoneinfo import ZoneInfo

from django.db import connection

from apps.analytics import hoster, speed

MSK = ZoneInfo("Europe/Minsk")


def cpu_pct(sec=5):
    def t():
        v = list(map(int, open("/proc/stat").readline().split()[1:]))
        return sum(v), v[3] + v[4]
    a, ai = t(); time.sleep(sec); b, bi = t()
    return round(100 * (1 - (bi - ai) / max(b - a, 1)), 1)


print("== Сервер")
print("CPU ядер", os.cpu_count(), "| загрузка за 5 с:", cpu_pct(), "% | loadavg", open("/proc/loadavg").read().strip())
mem = {l.split(":")[0]: int(l.split(":")[1].split()[0]) for l in open("/proc/meminfo")}
print("Память, ГБ: всего", round(mem["MemTotal"] / 1e6, 2), "свободно", round(mem["MemAvailable"] / 1e6, 2),
      "swap занят", round((mem["SwapTotal"] - mem["SwapFree"]) / 1e6, 2))
up = float(open("/proc/uptime").read().split()[0])
print("Без перезагрузки, ч:", round(up / 3600, 1))
st = os.statvfs("/")
print("Диск свободно ГБ", round(st.f_bavail * st.f_frsize / 1e9, 1), "из", round(st.f_blocks * st.f_frsize / 1e9, 1))

print("== hoster.by (кнопка «Сервер» в боте)")
import urllib.request
try:
    print("внешний IP сервера:", urllib.request.urlopen("https://api.ipify.org", timeout=10).read().decode())
except Exception as e:  # noqa: BLE001
    print("внешний IP: не узнал", type(e).__name__, e)
ak, sk = hoster._keys()
print("ключи: access", len(ak), "симв., secret", len(sk), "симв.; пробелы/кавычки:",
      any(ch in ak + sk for ch in " \"'"))
try:
    tok = hoster._token(fresh=True)
    print("токен: получен")
    orders = hoster._api("GET", "/cloud/orders")
    pl = orders.get("payload")
    print("заказы: тип", type(pl).__name__, "ключи ответа", list(orders)[:10])
    if isinstance(pl, list):
        for o in pl:
            print("  заказ", o.get("id"), "поля", sorted(o)[:12])
            vm = hoster._api("GET", f"/cloud/orders/{o['id']}/vm")
            vpl = vm.get("payload")
            print("   vm-ответ: тип", type(vpl).__name__, "ключи", sorted(vpl)[:10] if isinstance(vpl, dict) else "")
            vms = (vpl or {}).get("vm") if isinstance(vpl, dict) else vpl
            for v in vms or []:
                print("   машина", repr(v.get("name")), v.get("status"), "resources:", sorted((v.get("resources") or {}))[:8])
    elif isinstance(pl, dict):
        print("  payload ключи", sorted(pl)[:20])
    info = hoster.find_vm()
    print("find_vm:", hoster.summary(info))
except hoster.HosterError as e:
    print("ОШИБКА hoster:", e)
except Exception as e:  # noqa: BLE001
    import traceback; traceback.print_exc()

print("== PostgreSQL")
with connection.cursor() as c:
    c.execute("show max_connections"); print("max_connections", c.fetchone()[0])
    c.execute("select coalesce(state,'?'), count(*) from pg_stat_activity group by 1 order by 2 desc"); print("подключения", c.fetchall())
    c.execute("select pg_size_pretty(pg_database_size(current_database()))"); print("размер базы", c.fetchone()[0])
    c.execute("select count(*) from pg_stat_activity where state<>'idle' and now()-query_start > interval '5 seconds'")
    print("запросов дольше 5 с:", c.fetchone()[0])

print("== Страницы по часам (Минск): запросов, ошибок 5xx, среднее и p95, мс")
now = speed.now()
h_now = int(now // 3600)
start = int(datetime(2026, 12, 5, 0, tzinfo=MSK).timestamp() // 3600)
for h in range(start, h_now + 1):
    stats = speed.merge(speed.store().hashes_get([f"h:{h}"]))
    if not stats:
        continue
    tot = speed.total(stats)
    on = [s for g, s in stats.items() if g.startswith("lynx:online")]
    on_n = sum(s.n for s in on)
    print(f"{datetime.fromtimestamp(h * 3600, MSK):%d.%m %H}:00  n={tot.n} err={tot.errors} "
          f"avg={round(tot.avg or 0)} p95={round(tot.p95 or 0)}  онлайн n={on_n}")

print("== Последние 15 минут")
m = int(now // 60)
stats = speed.merge(speed.store().hashes_get([f"m:{x}" for x in range(m - 15, m + 1)]))
tot = speed.total(stats) if stats else None
print("запросов", tot and tot.n, "ошибок", tot and tot.errors, "p95", tot and round(tot.p95 or 0))
print("Последние медленные/5xx:")
for raw in speed.store().lists_get(["slow"])[0][:10]:
    print("SLOW", raw)
