# Подробно: кто голосовал за Таранду и Данилова (16.12.2026). Только чтение.
DRY = True
import base64, csv, io, os, urllib.request
from collections import Counter

pw = os.environ.get("VOTE_ADMIN_PASSWORD", "")
req = urllib.request.Request("http://vote-api:8091/api/admin?format=voters_csv",
                             headers={"Authorization": "Basic " + base64.b64encode(("admin:" + pw).encode()).decode()})
rows = list(csv.reader(io.StringIO(urllib.request.urlopen(req, timeout=30).read().decode("utf-8-sig")), delimiter=";"))
head, rows = rows[0], rows[1:]
noms = head[5:]
for target, col in (("Карина Таранда", "Легкоатлетка года"), ("Никита Данилов", "Восходящая звезда. Мужчины U23")):
    i = 5 + noms.index(col)
    g = [r for r in rows if r[i] == target]
    print(f"\n######## {target}: {len(g)}")
    print("по дням:", Counter(r[0][:5] for r in g))
    print("по часам:", sorted(Counter(r[0][:8] for r in g).items()))
    print("подсети /24 (2+):", [x for x in Counter(".".join(r[4].split(".")[:3]) for r in g).most_common(15) if x[1] > 1])
    print("число голосов в бюллетене:", sorted(Counter(sum(1 for x in r[5:] if x) for r in g).items()))
    print("свежие id >8 млрд:", sum(int(r[3]) > 8_000_000_000 for r in g), "без ника:", sum(not r[2] for r in g))
    for j, nm in enumerate(noms):
        c = Counter(r[5 + j] for r in g if r[5 + j])
        print(f"  с ним же {nm}: {c.most_common(3)}")
    print("время | имя | ник | id | IP | голосов")
    for r in g:
        print(" |", r[0], "|", r[1], "|", r[2] or "-", "|", r[3], "|", r[4], "|", sum(1 for x in r[5:] if x))
