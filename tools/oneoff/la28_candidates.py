# Кандидаты на ОИ 2028 (Лос-Анджелес): лучшие белорусы в олимпийских видах, ЛР/СБ, прогноз на 2027 и 2028,
# вероятность норматива World Athletics LA28 и «зоны рейтинга». Только чтение, ничего не пишет (Дима, 09.12.2026).
import json
from collections import defaultdict

from apps.analytics import forecast as F
from apps.analytics.progress import fmt, squads
from apps.athletes.models import Athlete

DRY = True

# Нормативы LA28 (World Athletics, версия 9.11.2026): код вида → (М, Ж)
STD = {
    "run-100": (9.93, 10.96), "run-200": (19.95, 22.25), "run-400": (44.40, 49.90), "run-800": (103.00, 117.00),
    "run-1500": (210.00, 237.50), "run-5000": (770.00, 874.00), "run-10000": (1608.00, 1830.00),
    "hurdles-110": (13.18, None), "hurdles-100": (None, 12.58), "hurdles-400": (48.00, 54.00),
    "steeple-3000": (487.50, 546.00), "high-jump": (2.32, 1.97), "pole-vault": (5.90, 4.80),
    "long-jump": (8.30, 6.90), "triple-jump": (17.35, 14.50), "shot-put": (21.50, 19.30),
    "discus": (67.20, 65.00), "hammer": (78.50, 74.00), "javelin": (85.50, 63.80),
    "combined-10": (8650, None), "combined-7": (None, 6550), "marathon": (7500.0, 8540.0),
    "walk-20km": (None, None), "walk-20000": (None, None), "walk-half": (None, None),
}
# Зона рейтинга: насколько хуже норматива обычно проходили по рейтингу в Париже-2024 (оценка), %
ZONE = {"sprint": 1.5, "endurance": 2.0, "jumps": 4.0, "vertical": 4.0, "throws": 4.5, "combined": 4.0}
LAST = 2026


def build_cells2(series, meta, until):
    """Изменение СБ за 2 года (y → y+2), признаки на y."""
    cells = F.Cells(F.MIN_CELL)
    for (a, d, _i), pts in series.items():
        info = meta.get((a, d))
        if not info:
            continue
        fam, sex, by, lower = info
        for y in pts:
            n = pts.get(y + 2)
            if n is None or y + 2 >= until or y < F.FIRST_FULL_SEASON:
                continue
            ch = F.change(pts[y].value, n.value, lower)
            if abs(ch) > 2 * F.MAX_CHANGE:
                continue
            for k in F.keys(fam, sex, y + 2 - by, *F.series_features(pts, y, lower)):
                cells.data[k].append(ch)
    return cells


series, meta, discs = F.load_series()
print("ВИДЫ:", sorted({d.code for d in discs.values() if "walk" in d.code or "marath" in d.code or "half" in d.code}))
team = squads()
cells1 = F.build_cells(series, meta, 2027)
cells2 = build_cells2(series, meta, 2027)
by_code = {d.code: d for d in discs.values()}
olymp = {by_code[c].pk: c for c in STD if c in by_code}

rows = defaultdict(list)
for (a, d_id, impl), pts in series.items():
    if d_id not in olymp or impl:
        continue
    recent = [y for y in (2025, 2026) if y in pts]
    if not recent:
        continue
    fam, sex, by, lower = meta[(a, d_id)]
    d = discs[d_id]
    code = olymp[d_id]
    std = STD[code][0 if sex == "M" else 1]
    best = min((pts[y].value for y in recent)) if lower else max(pts[y].value for y in recent)
    rows[(code, sex)].append((a, d, pts, fam, by, lower, std, best))

out = []
for (code, sex), lst in sorted(rows.items()):
    lower = lst[0][5]
    lst.sort(key=lambda r: r[7] if lower else -r[7])
    for i, (a, d, pts, fam, by, lower, std, best) in enumerate(lst):
        gap = -F.change(std, best, lower) if std else None   # плюс — хуже норматива, %
        if i >= 6 and (gap is None or gap > 8):
            continue
        base_year = max(y for y in pts if y <= LAST)
        r = {"code": code, "sex": sex, "rank": i + 1, "athlete": a, "birth": by, "unit": d.unit,
             "pb": None, "sb25": pts[2025].result if 2025 in pts else "", "sb26": pts[2026].result if 2026 in pts else "",
             "starts26": pts[2026].starts if 2026 in pts else 0, "best": fmt(best, d.unit),
             "std": fmt(std, d.unit) if std else "", "gap": round(gap, 2) if gap is not None else None}
        pby, pb = min(pts.items(), key=lambda kv: kv[1].value if lower else -kv[1].value)
        r["pb"], r["pb_year"] = pb.result, pby
        if base_year == 2026:
            feats = F.series_features(pts, 2026, lower)
            base = pts[2026].value
            for tgt, cells in ((2027, cells1), (2028, cells2)):
                ch, lvl = cells.lookup(F.keys(fam, sex, tgt - by, *feats))
                p = F.predict(base, lower, ch, lvl)
                if p:
                    r[f"f{tgt}"] = [fmt(p.expected, d.unit), fmt(p.lo50, d.unit), fmt(p.hi50, d.unit), fmt(p.hi, d.unit)]
                    if std:
                        zone = F.apply(std, -ZONE[fam], lower)
                        r[f"p_std{tgt}"] = round(F.probability(base, lower, ch, std) * 100)
                        r[f"p_zone{tgt}"] = round(F.probability(base, lower, ch, zone) * 100)
                        r["zone"] = fmt(zone, d.unit)
        out.append(r)

people = {x.pk: x for x in Athlete.objects.filter(pk__in={r["athlete"] for r in out}).select_related("region")}
for r in out:
    x = people[r["athlete"]]
    ys = team.get(x.pk, {})
    r["name"], r["region"] = x.full_name, (x.region.name if x.region else "")
    r["squad"] = ys.get(2027) or ys.get(2026, "")
    print("ROW", json.dumps(r, ensure_ascii=False))
print("ИТОГО", len(out))
