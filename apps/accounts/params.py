"""Параметры из адреса страницы: число в допустимых границах или None. Мусор в адресе не роняет страницу."""


def int_param(value, low: int = 1, high: int = 2_147_483_647) -> int | None:
    """«2005» → 2005; пусто, не число, «²» и число вне границ → None.

    isdecimal, а не isdigit: «²» для isdigit цифра, но int() на ней падает."""
    value = (value or "").strip()
    if not value.isdecimal() or len(value) > 10:
        return None
    number = int(value)
    return number if low <= number <= high else None


def year_param(value) -> int | None:
    """Год для фильтра по дате: вне 1–9999 база и datetime его не принимают."""
    return int_param(value, 1, 9999)
