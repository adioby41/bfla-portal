"""Названия видов для протоколов и Lynx."""

# Возраст пишется у всех групп, кроме взрослых: «Юноши U18», «Юниорки U20»
SEX_GROUP = {
    ("M", "SEN"): "Мужчины", ("F", "SEN"): "Женщины", ("X", "SEN"): "Смешанная",
    ("M", "MAS"): "Мужчины", ("F", "MAS"): "Женщины", ("X", "MAS"): "Смешанная",   # ветераны: группы внутри вида
    ("M", "U23"): "Мужчины U23", ("F", "U23"): "Женщины U23",
    ("M", "U20"): "Юниоры U20", ("F", "U20"): "Юниорки U20",
    ("M", "U18"): "Юноши U18", ("F", "U18"): "Девушки U18",
    ("M", "U16"): "Юноши U16", ("F", "U16"): "Девушки U16",
    ("M", "U14"): "Юноши U14", ("F", "U14"): "Девушки U14",
}


def sex_group(sex: str, category: str) -> str:
    if sex == "X":
        return "Смешанная" if category in ("SEN", "MAS") else f"Смешанная {category}"
    return SEX_GROUP.get((sex, category), "")


def _thousands(n: int) -> str:
    """10000 → «10 000», как в протоколах."""
    return f"{n:,}".replace(",", " ") if n >= 10000 else str(n)


def protocol_discipline(group: str, name: str, distance: int | None) -> str:
    """«Бег 10 000 метров», «Бег 60 метров с/б», «Ходьба 20 км», «Прыжок в длину»."""
    if group == "run" and distance:
        return f"Бег {_thousands(distance)} метров"
    if group == "hurdles" and distance:
        return f"Бег {distance} метров с/б"
    if group == "steeple" and distance:
        return f"Бег {distance} метров с/п"
    return name


def lynx_discipline(group: str, name: str, distance: int | None) -> str:
    """Короткое название для Lynx, как у eTiming: «Бег 10000», «Ходьба 20000»."""
    if group == "run" and distance:
        return f"Бег {distance}"
    if group == "hurdles" and distance:
        return f"Бег {distance} с/б"
    if group == "steeple" and distance:
        return f"Бег {distance} с/п"
    if group == "walk" and distance:
        return f"Ходьба {distance}"
    return name


def event_titles(event) -> tuple[str, str]:
    """(заголовок протокола, название для Lynx) для CompetitionEvent."""
    d = event.discipline
    group = sex_group(event.sex, event.age_group.category)
    protocol_name = protocol_discipline(d.group, d.name, d.distance_m)
    lynx_name = lynx_discipline(d.group, d.name, d.distance_m)
    if getattr(d, "short_track", False) and "шорт-трек" not in protocol_name:
        protocol_name += " шорт-трек"
        lynx_name += " шт"
    protocol = f"{protocol_name}. {group}"
    lynx = f"{lynx_name} {group}".strip()
    return protocol, lynx
