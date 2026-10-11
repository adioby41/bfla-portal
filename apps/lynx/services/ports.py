"""Порты приёма данных Lynx на сервере портала: какой ноутбук и что шлёт.

Порты разбиты на группы по 100: группа 0 это 2001-2031, группа 1 это 2101-2131, группа 2 это 2201-2231.
У соревнования в настройках своя группа, поэтому два соревнования могут идти одновременно: ноутбуки одного
стадиона шлют на порты своей группы.
"""

FIELD_NOTEBOOKS = 6
GROUPS = 3
GROUP_STEP = 100
FIRST_PORT = 2000


def group_label(group: int) -> str:
    base = FIRST_PORT + group * GROUP_STEP
    return f"Группа {group + 1}: порты {base + 1}–{base + 31}"


def _build() -> dict[int, tuple[str, str]]:
    ports: dict[int, tuple[str, str]] = {}
    for group in range(GROUPS):
        base = FIRST_PORT + group * GROUP_STEP
        tag = f"[группа {group + 1}] "
        for n in range(1, FIELD_NOTEBOOKS + 1):
            ports[base + n] = (f"{tag}FieldLynx, ноутбук {n}: результаты", "field")
            ports[base + 20 + n] = (f"{tag}FieldLynx, ноутбук {n}: табло (кто в секторе, таймер)", "field_board")
        ports[base + 11] = (f"{tag}FinishLynx: стартовые и результаты", "finish")
        ports[base + 12] = (f"{tag}Реакция (фальстарт)", "reaction")
        ports[base + 31] = (f"{tag}FinishLynx: часы (бегущее время)", "finish_board")
    return dict(sorted(ports.items()))


PORTS = _build()


def describe(port: int) -> str:
    return PORTS.get(port, ("Неизвестный порт", ""))[0]


def port_info(port: int) -> tuple[int, str, int] | None:
    """Порт → (группа 0..2, роль, номер ноутбука или 0). None, если порт не наш."""
    if port not in PORTS:
        return None
    group, offset = divmod(port - FIRST_PORT, GROUP_STEP)
    role = PORTS[port][1]
    notebook = offset if role == "field" else offset - 20 if role == "field_board" else 0
    return group, role, notebook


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
