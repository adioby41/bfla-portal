"""Только чтение: проверка прогноза чемпионата РБ в помещении на настоящей базе (точность на прошлых чемпионатах,
прогноз 60 м на ближайший чемпионат). Ничего не записывает."""
DRY = True

import time
from django.utils import timezone
from apps.analytics import champ_forecast as cf

t = time.time()
hist, champs, disc = cf.load()
print("загрузка", round(time.time() - t, 1), "с; чемпионатов (вид×пол×год):", len(champs))
by_year = {}
for c in champs:
    by_year.setdefault(c.year, []).append(f"{c.code}/{c.sex}:{len(c.results)}")
for y in sorted(by_year):
    print(y, len(by_year[y]), " ".join(by_year[y]))
today = timezone.localdate()
target = cf.target_year({c.year for c in champs}, today)
t = time.time()
acc = cf._accuracy(target)
print("проверка", round(time.time() - t, 1), "с")
for k, v in acc.items():
    print(k, v)
for code in ("run-60", "long-jump", "high-jump"):
    for sex in ("M", "F"):
        t = time.time()
        d = cf._event_forecast(code, sex, target, today)
        print(f"\n{code} {sex} {target} ({d['mode']}, {round(time.time() - t, 1)} с):", {k: d["summary"].get(k + "_s") for k in ("winner", "third", "third_lo", "third_hi")}, "сенсация", d["summary"].get("sensation_pct"))
        for r in d["rows"][:6]:
            print(" ", r["name"], r["base"], r["source"], r["mu_s"], r["lo_s"], r["hi_s"], r["p1_pct"], r["podium_pct"], "ЛР", r["pb_pct"], "n", r["n"])
        y = target - 1
        d = cf._event_forecast(code, sex, y, today)
        print(f" {y}: факт победитель {d['summary'].get('fact_winner')} 3-е {d['summary'].get('fact_third')}; прогноз {d['summary'].get('winner_s')} / {d['summary'].get('third_s')}")
        for r in d["rows"][:5]:
            print("  ", r["name"], r["mu_s"], r["podium_pct"], "факт", r["fact"], r["place"])
