"""Медали из достижений для карточки: только 1–3 места, сгруппированы по старту и месту со счётчиком."""
import re

# старт → (кто чемпион, чей призёр)
TITLES = {  # порядок словаря = порядок карточек: ОИ, ЧМ, ЧЕ, ЧМ U20, ЧМ U18, ЧЕ U23, ЧЕ U20, ЧЕ U18, ЮОИ, ЧРБ, ЧРБ в помещении
    "Олимпийские игры": ("Олимпийский чемпион", "Олимпийских игр"),
    "Чемпионат мира": ("Чемпион мира", "чемпионата мира"),
    "Чемпионат мира в помещении": ("Чемпион мира в помещении", "чемпионата мира в помещении"),
    "Чемпионат Европы": ("Чемпион Европы", "чемпионата Европы"),
    "Чемпионат Европы в помещении": ("Чемпион Европы в помещении", "чемпионата Европы в помещении"),
    "Чемпионат мира U20": ("Чемпион мира U20", "чемпионата мира U20"),
    "Чемпионат мира U18": ("Чемпион мира U18", "чемпионата мира U18"),
    "Чемпионат Европы U23": ("Чемпион Европы U23", "чемпионата Европы U23"),
    "Чемпионат Европы U20": ("Чемпион Европы U20", "чемпионата Европы U20"),
    "Чемпионат Европы U18": ("Чемпион Европы U18", "чемпионата Европы U18"),
    "Юношеские Олимпийские игры": ("Чемпион Юношеских Олимпийских игр", "Юношеских Олимпийских игр"),
    "Чемпионат Беларуси": ("Чемпион Беларуси", "чемпионата Беларуси"),
    "Чемпионат Беларуси в помещении": ("Чемпион Беларуси в помещении", "чемпионата Беларуси в помещении"),
}
ORDER = list(TITLES)
# Сортировка по старту в порядке TITLES (в помещении — сразу за летним), внутри старта золото, серебро, бронза


def level(category: str) -> int:
    return ORDER.index(category.removesuffix(" в помещении")) if category.removesuffix(" в помещении") in ORDER else len(ORDER)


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
        elif not times:
            # дата неизвестна, но год есть в названии («Чемпионат мира 1991, Токио»)
            year = re.search(r"\b(19[5-9]\d|20\d\d)\b", a.competition or "")
            if year:
                g["years"].add(int(year.group(1)))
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
                    "rank": (level(category), category.endswith(" в помещении"), place)})
    return sorted(out, key=lambda x: x["rank"])
