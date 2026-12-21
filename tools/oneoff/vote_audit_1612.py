# Проверка голосов vote.bfla.eu на накрутку (16.12.2026). Только чтение: берёт выгрузку
# «кто за кого» у vote-api по внутренней сети и печатает подозрительные группы. Ничего не меняет.
DRY = True
import base64, csv, io, json, os, statistics, urllib.request
from collections import Counter, defaultdict

pw = os.environ.get("VOTE_ADMIN_PASSWORD", "")
req = urllib.request.Request("http://vote-api:8091/api/admin?format=voters_csv",
                             headers={"Authorization": "Basic " + base64.b64encode(("admin:" + pw).encode()).decode()})
raw = urllib.request.urlopen(req, timeout=30).read().decode("utf-8-sig")
rows = list(csv.reader(io.StringIO(raw), delimiter=";"))
head, rows = rows[0], rows[1:]
noms = head[5:]
P = []
for r in rows:
    d, hm = r[0].split(" ")
    day, mon = d.split(".")
    h, m = hm.split(":")
    t = (int(mon) * 31 + int(day)) * 1440 + int(h) * 60 + int(m)
    P.append({"t": t, "when": r[0], "name": r[1], "nick": r[2], "id": int(r[3]), "ip": r[4],
              "v": tuple(r[5:]), "n": sum(1 for x in r[5:] if x)})
print("ГОЛОСОВАВШИХ", len(P), "ГОЛОСОВ", sum(p["n"] for p in P))

# 1. Итоги по номинациям
for i, nm in enumerate(noms):
    c = Counter(p["v"][i] for p in P if p["v"][i])
    tot = sum(c.values())
    print(f"\n== {nm}: {tot}: " + "; ".join(f"{k} {v} ({v*100//max(tot,1)}%)" for k, v in c.most_common()))

# 2. По дням и часам
byday = Counter(p["when"][:5] for p in P)
print("\nНОВЫХ ГОЛОСУЮЩИХ ПО ДНЯМ", dict(sorted(byday.items(), key=lambda x: (x[0][3:], x[0][:2]))))
win = Counter(p["t"] // 15 for p in P)
vals = list(win.values())
mu = statistics.mean(vals); sd = statistics.pstdev(vals) or 1
print(f"окна по 15 мин: среднее {mu:.1f}, откл {sd:.1f}, максимум {max(vals)}")
peaks = sorted([w for w, c in win.items() if c >= max(8, mu + 4 * sd)])
for w in peaks:
    grp = [p for p in P if p["t"] // 15 == w]
    print(f"\nВСПЛЕСК {grp[0]['when']}: {len(grp)} новых за 15 мин")
    for i, nm in enumerate(noms):
        c = Counter(p["v"][i] for p in grp if p["v"][i])
        if c:
            k, v = c.most_common(1)[0]
            print(f"   {nm}: {k} {v}/{sum(c.values())}")
    ips = Counter(p["ip"] for p in grp)
    print("   IP:", ips.most_common(5))

# 3. Много аккаунтов с одного IP
byip = defaultdict(list)
for p in P:
    byip[p["ip"]].append(p)
print("\nIP С 3+ АККАУНТАМИ:", sum(1 for v in byip.values() if len(v) >= 3))
for ip, grp in sorted(byip.items(), key=lambda x: -len(x[1])):
    if len(grp) < 3:
        break
    span = max(p["t"] for p in grp) - min(p["t"] for p in grp)
    same = Counter(p["v"] for p in grp).most_common(1)[0][1]
    print(f"\nIP {ip}: {len(grp)} акк., за {span} мин, одинаковых бюллетеней {same}")
    for i, nm in enumerate(noms):
        c = Counter(p["v"][i] for p in grp if p["v"][i])
        if c:
            k, v = c.most_common(1)[0]
            if v >= 3:
                print(f"   {nm}: {k} {v}/{sum(c.values())}")
    for p in sorted(grp, key=lambda p: p["t"])[:25]:
        print(f"   {p['when']} {p['name']} {p['nick'] or '-'} id={p['id']} голосов={p['n']}")

# 4. Одинаковые бюллетени (3+ номинации) у многих аккаунтов
same = defaultdict(list)
for p in P:
    if p["n"] >= 3:
        same[p["v"]].append(p)
print("\nОДИНАКОВЫЕ БЮЛЛЕТЕНИ (5+ аккаунтов):")
for v, grp in sorted(same.items(), key=lambda x: -len(x[1])):
    if len(grp) < 5:
        break
    ips = Counter(p["ip"] for p in grp)
    span = max(p["t"] for p in grp) - min(p["t"] for p in grp)
    print(f"\n{len(grp)} акк., разных IP {len(ips)}, за {span} мин: " + " | ".join(x for x in v if x))
    print("   частые IP:", ips.most_common(3))

# 5. Признаки «пустых» аккаунтов: без ника, свежие id, голос только в одной номинации
newid = 8_000_000_000
print("\nПО НОМИНАНТАМ: доля голосов от свежих id (>8 млрд), без ника, с IP где 5+ аккаунтов, один голос на весь бюллетень")
big = {ip for ip, g in byip.items() if len(g) >= 5}
for i, nm in enumerate(noms):
    grp = defaultdict(list)
    for p in P:
        if p["v"][i]:
            grp[p["v"][i]].append(p)
    for k, g in sorted(grp.items(), key=lambda x: -len(x[1])):
        n = len(g)
        f = lambda c: f"{c*100//n}%"
        print(f"   {nm} / {k}: {n}; свежие {f(sum(p['id']>newid for p in g))}; без ника {f(sum(not p['nick'] for p in g))}; "
              f"IP5+ {f(sum(p['ip'] in big for p in g))}; только 1 голос {f(sum(p['n']==1 for p in g))}")
allp = len(P)
print(f"\nВСЕГО: свежие id {sum(p['id']>newid for p in P)*100//allp}%, без ника {sum(not p['nick'] for p in P)*100//allp}%, "
      f"один голос {sum(p['n']==1 for p in P)*100//allp}%")

# 6. Что пришло после первой проверки (16.12 15:00): по номинантам и одноголосые пачки
cut = (12 * 31 + 16) * 1440 + 15 * 60
new = [p for p in P if p["t"] >= cut]
print(f"\nПОСЛЕ 16.12 15:00: {len(new)} новых голосующих")
for i, nm in enumerate(noms):
    c = Counter(p["v"][i] for p in new if p["v"][i])
    print(f"   {nm}: " + "; ".join(f"{k} {v}" for k, v in c.most_common()))
print("\nОДНОГОЛОСЫЕ ПАЧКИ (3+ бюллетеня с 1 голосом за одного номинанта в пределах 30 мин):")
single = sorted([p for p in P if p["n"] == 1], key=lambda p: p["t"])
for i, nm in enumerate(noms):
    by = defaultdict(list)
    for p in single:
        if p["v"][i]:
            by[p["v"][i]].append(p)
    for k, g in by.items():
        j = 0
        while j < len(g):
            k2 = j
            while k2 + 1 < len(g) and g[k2 + 1]["t"] - g[j]["t"] <= 30:
                k2 += 1
            if k2 - j + 1 >= 3:
                print(f"\n {nm} / {k}: {k2-j+1} шт. с {g[j]['when']} по {g[k2]['when']}")
                for p in g[j:k2 + 1]:
                    print(f"   {p['when']} {p['name']} {p['nick'] or '-'} id={p['id']} ip={p['ip']}")
                j = k2 + 1
            else:
                j += 1
