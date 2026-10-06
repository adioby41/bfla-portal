"""Начальный справочник дисциплин: 43 вида из старой Excel-заявки плюс ходьба из судейского Excel."""

# (code, name, short_name как в судейском Excel, group, unit, distance_m, indoor, outdoor, lynx_code)
RUN = [60, 100, 200, 300, 400, 600, 800, 1000, 1500, 2000, 3000, 5000, 10000]
HURDLES = [60, 100, 110, 300, 400]
STEEPLE = [2000, 3000]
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
