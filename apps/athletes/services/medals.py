"""Медали из достижений для карточки: только 1–3 места, сгруппированы по старту и месту со счётчиком."""
import re

# старт → (кто чемпион, чей призёр)
TITLES = {
    "Олимпийские игры": ("Олимпийский чемпион", "Олимпийских игр"),
    "Чемпионат мира": ("Чемпион мира", "чемпионата мира"),
    "Чемпионат мира в помещении": ("Чемпион мира в помещении", "чемпионата мира в помещении"),
    "Чемпионат Европы": ("Чемпион Европы", "чемпионата Европы"),
    "Чемпионат Европы в помещении": ("Чемпион Европы в помещении", "чемпионата Европы в помещении"),
    "Кубок мира": ("Обладатель Кубка мира", "Кубка мира"),
    "Континентальный кубок": ("Обладатель Континентального кубка", "Континентального кубка"),
    "Финал World Athletics": ("Победитель Финала World Athletics", "Финала World Athletics"),
    "Европейские игры": ("Чемпион Европейских игр", "Европейских игр"),
    "Универсиада": ("Чемпион Универсиады", "Универсиады"),
}
ORDER = list(TITLES)
MEDAL = {1: ("gold", "Золотой"), 2: ("silver", "Серебряный"), 3: ("bronze", "Бронзовый")}


def medals(achievements, female: bool = False) -> list[dict]:
    groups = {}
    for a in achievements:
        m = re.match(r"\d+", a.place or "")
        place = int(m.group()) if m else 0
        if place not in (1, 2, 3):
            continue
        times = re.search(r"(\d+)\s*раз", a.competition or "")
        g = groups.setdefault((a.category, place), {"count": 0, "years": set()})
        g["count"] += int(times.group(1)) if times and not a.date else 1
        if a.date:
            g["years"].add(a.date.year)
    out = []
    for (category, place), g in groups.items():
        champion, of = TITLES.get(category, (None, None))
        if place == 1:
            title = champion or f"Победитель: {category}"
            if female and champion:
                title = (title.replace("Олимпийский чемпион", "Олимпийская чемпионка").replace("Чемпион ", "Чемпионка ")
                         .replace("Обладатель", "Обладательница").replace("Победитель", "Победительница"))
        else:
            adj = MEDAL[place][1]
            title = f"{adj} призёр {of}" if of else f"{adj} призёр: {category}"
        out.append({"title": title, "medal": MEDAL[place][0], "place": place, "count": g["count"],
                    "years": ", ".join(str(y) for y in sorted(g["years"])),
                    "rank": (place, ORDER.index(category) if category in ORDER else 99)})
    return sorted(out, key=lambda x: x["rank"])
