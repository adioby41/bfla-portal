"""Начальный справочник регионов и разбор строки принадлежности."""

# (название, тип, код Lynx)
INITIAL_REGIONS = [
    ("Брестская", "oblast", "Br"),
    ("Витебская", "oblast", "Vt"),
    ("Гомельская", "oblast", "Gm"),
    ("Гродненская", "oblast", "Gr"),
    ("Минская", "oblast", "Mn"),
    ("Могилевская", "oblast", "Mg"),
    ("г.Минск", "city", "Mi"),
]

# Как сборная региона называется в заявках
REGION_TEAM_NAMES = {
    "Брестская": "Брестская область",
    "Витебская": "Витебская область",
    "Гомельская": "Гомельская область",
    "Гродненская": "Гродненская область",
    "Минская": "Минская область",
    "Могилевская": "Могилевская область",
    "г.Минск": "г.Минск",
}


def normalize_region_name(name: str) -> str:
    name = " ".join(name.split())
    # «г. Минск», «г.минск» → «г.Минск»
    if name.lower().replace(" ", "") == "г.минск":
        return "г.Минск"
    return name


def split_affiliation(value: str) -> tuple[str, str | None]:
    """«Гродненская-г.Минск» → ("Гродненская", "г.Минск"). Первый регион x1, второй x0.5."""
    parts = [normalize_region_name(p) for p in value.split("-") if p.strip()]
    if not parts:
        raise ValueError("пустая принадлежность")
    if len(parts) > 2:
        raise ValueError(f"больше двух регионов в принадлежности: {value!r}")
    return parts[0], parts[1] if len(parts) == 2 else None
