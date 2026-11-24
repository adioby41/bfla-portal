"""Топ-10 результатов для карточки: по очкам WA; у кого очков нет (дети, юношеские снаряды) — 10 лучших в основном виде."""
from collections import Counter

from .wa_points import best_points

TOP = 10


def top_results(athlete, results, main_codes=()) -> tuple[str, list]:
    """results — ProtocolResult с discipline. Возвращает (режим, строки): «points» с r.wa_points или «best»."""
    # ручной хронометраж спринта — только в списке результатов, в топ не идёт
    rows = [r for r in results if r.value is not None and not r.hand_timed]
    scored = []
    for r in rows:
        pts = best_points(r, athlete)
        if pts:
            r.wa_points = pts
            scored.append(r)
    if scored:
        return "points", sorted(scored, key=lambda r: (-r.wa_points, r.date))[:TOP]
    if not rows:
        return "", []
    codes = [c for c in main_codes if any(r.discipline.code == c for r in rows)]
    code = codes[0] if codes else Counter(r.discipline.code for r in rows).most_common(1)[0][0]
    same = [r for r in rows if r.discipline.code == code and not r.wind_assisted]
    lower = same[0].discipline.lower_is_better if same else True
    return "best", sorted(same, key=lambda r: (r.value if lower else -r.value, r.date))[:TOP]
