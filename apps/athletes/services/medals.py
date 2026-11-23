"""Медали из достижений для карточки: только 1–3 места, сгруппированы по старту и месту со счётчиком."""
import re

# старт → (кто чемпион, чей призёр)
TITLES = {  # только ОИ, ЧМ, ЧЕ и чемпионаты Беларуси; порядок словаря = порядок карточек: взрослые, затем молодёжные и юниорские
    "Олимпийские игры": ("Олимпийский чемпион", "Олимпийских игр"),
    "Чемпионат мира": ("Чемпион мира", "чемпионата мира"),
    "Чемпионат мира в помещении": ("Чемпион мира в помещении", "чемпионата мира в помещении"),
    "Чемпионат Европы": ("Чемпион Европы", "чемпионата Европы"),
    "Чемпионат Европы в помещении": ("Чемпион Европы в помещении", "чемпионата Европы в помещении"),
    "Первенство мира U20": ("Победитель первенства мира U20", "первенства мира U20"),
    "Первенство мира U18": ("Победитель первенства мира U18", "первенства мира U18"),
    "Первенство Европы U23": ("Победитель первенства Европы U23", "первенства Европы U23"),
    "Первенство Европы U20": ("Победитель первенства Европы U20", "первенства Европы U20"),
    "Первенство Европы U18": ("Победитель первенства Европы U18", "первенства Европы U18"),
    "Чемпионат Беларуси": ("Чемпион Беларуси", "чемпионата Беларуси"),
    "Чемпионат Беларуси в помещении": ("Чемпион Беларуси в помещении", "чемпионата Беларуси в помещении"),
}
ORDER = list(TITLES)
MEDAL = {1: ("gold", "Золотой"), 2: ("silver", "Серебряный"), 3: ("bronze", "Бронзовый")}


def medals(achievements, female: bool = False) -> list[dict]:
    groups = {}
    for a in achievements:
        m = re.match(r"\d+", a.place or "")
        place = int(m.group()) if m else 0
        if place not in (1, 2, 3) or a.category not in TITLES:
            continue
        times = re.search(r"(\d+)\s*раз", a.competition or "")
        g = groups.setdefault((a.category, place), {"count": 0, "years": set()})
        g["count"] += int(times.group(1)) if times and not a.date else 1
        if a.date:
            g["years"].add(a.date.year)
    out = []
    for (category, place), g in groups.items():
        champion, of = TITLES[category]
        if place == 1:
            title = champion
            if female:
                title = (title.replace("Олимпийский чемпион", "Олимпийская чемпионка").replace("Чемпион ", "Чемпионка ")
                         .replace("Обладатель", "Обладательница").replace("Победитель", "Победительница"))
        else:
            adj = MEDAL[place][1]
            title = f"{adj} призёр {of}"
        out.append({"title": title, "medal": MEDAL[place][0], "place": place, "count": g["count"],
                    "years": ", ".join(str(y) for y in sorted(g["years"])),
                    "rank": (ORDER.index(category), place)})
    return sorted(out, key=lambda x: x["rank"])
