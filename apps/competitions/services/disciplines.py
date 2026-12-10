"""Справочник дисциплин.

initial_disciplines() — исходный список для миграции 0002 (не менять: на нём стоит история базы).
short_track_disciplines() — виды шорт-трека по правилам World Athletics (C1.1, «sh»).
"""

# (code, name, short_name как в судейском Excel, group, unit, distance_m, indoor, outdoor, lynx_code)
RUN = [60, 100, 200, 300, 400, 600, 800, 1000, 1500, 2000, 3000, 5000, 10000]
HURDLES = [60, 100, 110, 300, 400]
STEEPLE = [1500, 2000, 3000]
WALK_KM = [2, 3, 5, 10, 20, 35, 50]

INDOOR_RUN = {60, 200, 300, 400, 600, 800, 1000, 1500, 3000}


def initial_disciplines() -> list[dict]:
    items: list[dict] = []
    order = 0

    def add(**kw):
        nonlocal order
        order += 10
        kw.setdefault("indoor", True)
        kw.setdefault("outdoor", True)
        kw.setdefault("distance_m", None)
        kw.setdefault("lynx_code", "")
        kw["sort_order"] = order
        items.append(kw)

    for d in RUN:
        add(code=f"run-{d}", name=f"{d} м", short_name=str(d), group="run", unit="time",
            distance_m=d, indoor=d in INDOOR_RUN, outdoor=d != 60)
    for d in HURDLES:
        add(code=f"hurdles-{d}", name=f"{d} м с/б", short_name=f"{d}сб", group="hurdles", unit="time",
            distance_m=d, indoor=d == 60, outdoor=d != 60)
    for d in STEEPLE:
        add(code=f"steeple-{d}", name=f"{d} м с/п", short_name=f"{d}сп", group="steeple", unit="time",
            distance_m=d, indoor=False)
    for km in WALK_KM:
        add(code=f"walk-{km}km", name=f"Ходьба {km} км", short_name=f"{km}км_сх", group="walk", unit="time",
            distance_m=km * 1000, indoor=km <= 5)
    add(code="walk-half-marathon", name="Ходьба полумарафон", short_name="пм_сх", group="walk", unit="time",
        distance_m=21097, indoor=False)
    add(code="walk-marathon", name="Ходьба марафон", short_name="марафон_сх", group="walk", unit="time",
        distance_m=42195, indoor=False)

    add(code="high-jump", name="Прыжок в высоту", short_name="высота", group="jump_v", unit="distance", lynx_code="HJ1")
    add(code="pole-vault", name="Прыжок с шестом", short_name="шест", group="jump_v", unit="distance", lynx_code="PV1")
    add(code="long-jump", name="Прыжок в длину", short_name="длина", group="jump_h", unit="distance", lynx_code="LJ1")
    add(code="triple-jump", name="Тройной прыжок", short_name="тройной", group="jump_h", unit="distance", lynx_code="TJ1")

    add(code="shot-put", name="Толкание ядра", short_name="ядро", group="throw", unit="distance", lynx_code="SP1")
    add(code="discus", name="Метание диска", short_name="диск", group="throw", unit="distance", indoor=False, lynx_code="DT1")
    add(code="javelin", name="Метание копья", short_name="копье", group="throw", unit="distance", indoor=False, lynx_code="JT1")
    add(code="hammer", name="Метание молота", short_name="молот", group="throw", unit="distance", indoor=False, lynx_code="HT1")

    combined = {4: "Четырёхборье", 5: "Пятиборье", 6: "Шестиборье", 7: "Семиборье",
                8: "Восьмиборье", 9: "Девятиборье", 10: "Десятиборье"}
    for n, title in combined.items():
        add(code=f"combined-{n}", name=title, short_name=f"{n}-борье", group="combined", unit="points",
            indoor=n in (5, 7), outdoor=n not in (5,))

    add(code="relay", name="Эстафета", short_name="эст", group="relay", unit="time")
    return items


# Короткие названия из судейского Excel, которые записаны иначе
EXCEL_ALIASES = {"копьё": "копье", "эстафета": "эст"}


# Виды шорт-трека (круг 200 м) по World Athletics: бег 200-5000 м, ходьба 3000 и 5000 м, семиборье.
# 60 м и 60 м с/б одни и те же на любой арене, поэтому отдельного шорт-трека у них нет.
SHORT_TRACK_RUN = [200, 300, 400, 600, 800, 1000, 1500, 2000, 3000, 5000]
SHORT_TRACK_WALK = [3000, 5000]


def short_track_disciplines() -> list[dict]:
    items = []
    order = 2000
    for d in SHORT_TRACK_RUN:
        order += 10
        items.append(dict(code=f"run-{d}-sh", name=f"{d} м шорт-трек", short_name=f"{d}шт", group="run",
                          unit="time", distance_m=d, short_track=True, sort_order=order))
    for m in SHORT_TRACK_WALK:
        order += 10
        items.append(dict(code=f"walk-{m}-sh", name=f"Ходьба {m} м шорт-трек", short_name=f"{m}шт_сх", group="walk",
                          unit="time", distance_m=m, short_track=True, sort_order=order))
    items.append(dict(code="combined-7-sh", name="Семиборье шорт-трек", short_name="7-борье шт", group="combined",
                      unit="points", short_track=True, sort_order=order + 10))
    return items


# Дисциплина стадиона → её вариант на шорт-треке
def short_track_code(code: str) -> str | None:
    for item in short_track_disciplines():
        if item["code"].removesuffix("-sh") == code.replace("walk-3km", "walk-3000").replace("walk-5km", "walk-5000"):
            return item["code"]
    return None


# Эстафеты: 4 человека в команде. Смешанные: 2 мужчины и 2 женщины, очерёдность выбирает представитель
RELAYS = [  # (код, название, короткое, шорт-трек, смешанная, дистанция всей эстафеты)
    ("relay-4x100", "Эстафета 4×100 м", "4х100", False, False, 400),
    ("relay-4x400", "Эстафета 4×400 м", "4х400", False, False, 1600),
    ("relay-4x200-sh", "Эстафета 4×200 м шорт-трек", "4х200шт", True, False, 800),
    ("relay-4x400-sh", "Эстафета 4×400 м шорт-трек", "4х400шт", True, False, 1600),
    ("relay-mixed-4x100", "Смешанная эстафета 4×100 м", "см4х100", False, True, 400),
    ("relay-mixed-4x400", "Смешанная эстафета 4×400 м", "см4х400", False, True, 1600),
    ("relay-mixed-4x200-sh", "Смешанная эстафета 4×200 м шорт-трек", "см4х200шт", True, True, 800),
    ("relay-mixed-4x400-sh", "Смешанная эстафета 4×400 м шорт-трек", "см4х400шт", True, True, 1600),
    # Шведская эстафета спартакиады ДЮСШ в манеже: три этапа 600, 400 и 200 м
    ("relay-600-400-200-sh", "Эстафета 600+400+200 м шорт-трек", "600+400+200шт", True, False, 1200),
]


def relay_disciplines() -> list[dict]:
    items = []
    order = 3000
    for code, name, short, short_track, mixed, distance in RELAYS:
        order += 10
        items.append(dict(code=code, name=name, short_name=short, group="relay", unit="time", distance_m=distance,
                          short_track=short_track, indoor=short_track, outdoor=not short_track, sort_order=order))
    return items


# Виды из профилей WA/EA, которых не было в справочнике: короткие и нестандартные дистанции, шоссе, миля, 4×800
EXTRA = [  # (код, название, короткое, группа, дистанция, шорт-трек, порядок)
    ("run-50", "50 м", "50", "run", 50, False, 5),
    ("run-150", "150 м", "150", "run", 150, False, 25),
    ("run-mile", "Миля", "миля", "run", 1609, False, 97),
    ("run-mile-sh", "Миля шорт-трек", "миля шт", "run", 1609, True, 98),
    ("hurdles-50", "50 м с/б", "50сб", "hurdles", 50, False, 135),
    ("walk-15km", "Ходьба 15 км", "15км_сх", "walk", 15000, False, 245),
    ("road-5km", "Бег по шоссе 5 км", "5км", "run", 5000, False, 3100),
    ("road-10km", "Бег по шоссе 10 км", "10км", "run", 10000, False, 3110),
    ("road-15km", "Бег по шоссе 15 км", "15км", "run", 15000, False, 3120),
    ("road-20km", "Бег по шоссе 20 км", "20км", "run", 20000, False, 3130),
    ("road-25km", "Бег по шоссе 25 км", "25км", "run", 25000, False, 3135),
    ("half-marathon", "Полумарафон", "пм", "run", 21097, False, 3140),
    ("marathon", "Марафон", "марафон", "run", 42195, False, 3150),
    ("relay-4x800", "Эстафета 4×800 м", "4х800", "relay", 3200, False, 3025),
]


def extra_disciplines() -> list[dict]:
    return [dict(code=c, name=n, short_name=s, group=g, unit="time", distance_m=d, short_track=sh, sort_order=o)
            for c, n, s, g, d, sh, o in EXTRA]
