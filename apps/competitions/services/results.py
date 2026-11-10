"""Формат результата по дисциплине: шаблон ввода, разумные пределы и запись как в протоколе."""

from dataclasses import dataclass
from decimal import ROUND_CEILING, Decimal


@dataclass(frozen=True)
class ResultSpec:
    mask: str  # шаблон для поля ввода
    example: str
    min_value: Decimal | None = None
    max_value: Decimal | None = None
    minutes: bool = False  # время пишется с минутами
    hours: bool = False


# Пределы для технических видов, метры: от слабого юношеского до выше мирового рекорда
FIELD_BOUNDS = {
    "high-jump": ("1.00", "2.60", "1.85"),
    "pole-vault": ("1.50", "6.50", "4.60"),
    "long-jump": ("3.00", "9.00", "7.45"),
    "triple-jump": ("7.00", "18.50", "15.80"),
    "shot-put": ("4.00", "24.00", "16.50"),
    "discus": ("10.00", "75.00", "52.30"),
    "javelin": ("15.00", "100.00", "65.40"),
    "hammer": ("10.00", "87.00", "62.10"),
}


def _time_example(seconds: float, minutes: bool, hours: bool) -> str:
    return format_time(Decimal(str(round(seconds, 2))), minutes, hours)


def result_spec(group: str, code: str, distance_m: int | None, unit: str) -> ResultSpec:
    if unit == "points":
        return ResultSpec("очки", "5600", Decimal(1000), Decimal(9500))
    if unit == "distance":
        lo, hi, example = FIELD_BOUNDS.get(code, ("0.50", "120.00", "6.80"))
        return ResultSpec("м.см", example, Decimal(lo), Decimal(hi))
    if not distance_m or group == "relay":
        return ResultSpec("сс.сс или м:сс.сс", "1:58.40")

    d = Decimal(distance_m)
    if group == "walk":
        fastest, slowest = d / Decimal("4.6"), d / Decimal("1.2")
    elif group in ("hurdles",):
        fastest, slowest = d / Decimal("9.5"), d / Decimal("2.5")
    elif distance_m <= 400:
        fastest, slowest = d / Decimal("10.5"), d / Decimal("2.5")
    elif distance_m <= 1000:
        # 500-1000 м: мировые рекорды быстрее 8 м/с (800 м 1:40.91), граница с запасом
        fastest, slowest = d / Decimal("8.4"), d / Decimal("2.2")
    else:
        fastest, slowest = d / Decimal("7.6"), d / Decimal("2.2")
    hours = group == "walk" and distance_m >= 20000
    minutes = not hours and distance_m > 400
    if hours:
        mask = "ч:мм:сс"
    elif minutes:
        mask = "мм:сс.сс" if distance_m >= 5000 else "м:сс.сс"
    else:
        mask = "сс.сс"
    typical = float(fastest) * 1.12
    return ResultSpec(mask, _time_example(typical, minutes, hours), fastest.quantize(Decimal("0.01")),
                      slowest.quantize(Decimal("0.01")), minutes, hours)


def format_time(value: Decimal, minutes: bool, hours: bool = False) -> str:
    """Секунды в запись протокола: 7.25, 1:58.40, 14:49.68, 1:25:30. Округление вверх до 0,01."""
    value = value.quantize(Decimal("0.01"), rounding=ROUND_CEILING)
    if hours:
        whole = int(value.to_integral_value(rounding=ROUND_CEILING))
        h, rest = divmod(whole, 3600)
        m, s = divmod(rest, 60)
        return f"{h}:{m:02d}:{s:02d}"
    if minutes or value >= 60:
        m, s = divmod(value, 60)
        return f"{int(m)}:{s:05.2f}"
    return f"{value:.2f}"


def format_result(value: Decimal, unit: str, spec: ResultSpec) -> str:
    if unit == "points":
        return str(int(value))
    if unit == "distance":
        return f"{value.quantize(Decimal('0.01')):.2f}"
    return format_time(value, spec.minutes, spec.hours)
