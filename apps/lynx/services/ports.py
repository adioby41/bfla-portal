"""Порты приёма данных Lynx на сервере портала: какой ноутбук и что шлёт."""

FIELD_NOTEBOOKS = 6


def _build() -> dict[int, tuple[str, str]]:
    ports: dict[int, tuple[str, str]] = {}
    for n in range(1, FIELD_NOTEBOOKS + 1):
        ports[2000 + n] = (f"FieldLynx, ноутбук {n}: результаты", "field")
        ports[2020 + n] = (f"FieldLynx, ноутбук {n}: табло (кто в секторе, таймер)", "field_board")
    ports[2011] = ("FinishLynx: результаты забега", "finish")
    ports[2012] = ("Реакция (фальстарт)", "reaction")
    ports[2031] = ("FinishLynx: табло (бегущее время)", "finish_board")
    return dict(sorted(ports.items()))


PORTS = _build()


def describe(port: int) -> str:
    return PORTS.get(port, ("Неизвестный порт", ""))[0]


def parse_ports(text: str) -> list[int]:
    """«2001-2006,2011» → [2001, …, 2006, 2011]."""
    result: list[int] = []
    for part in (text or "").replace(" ", "").split(","):
        if not part:
            continue
        if "-" in part:
            lo, hi = part.split("-", 1)
            result.extend(range(int(lo), int(hi) + 1))
        else:
            result.append(int(part))
    return sorted(set(result))
