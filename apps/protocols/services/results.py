"""Чистые правила результатов: округление времени, фальстарт, ветер, места с учётом равенства.

Правила World Athletics: время округляется вверх до 0,01; реакция меньше 0,100 — фальстарт;
ветер больше +2,0 — результат не идёт в рекорды и ЛР; в горизонтальных прыжках и метаниях равенство
по следующей лучшей попытке, в вертикальных по попыткам."""

from dataclasses import dataclass, field
from decimal import ROUND_CEILING, Decimal

FALSE_START_BELOW = Decimal("0.100")
WIND_LIMIT = Decimal("2.0")


def round_time_up(seconds: Decimal) -> Decimal:
    """10.391 → 10.40; 10.390 → 10.39."""
    return seconds.quantize(Decimal("0.01"), rounding=ROUND_CEILING)


def format_time(seconds: Decimal) -> str:
    """10.39 → «10.39», 1760.86 → «29:20.86», 3723.45 → «1:02:03.45»."""
    value = round_time_up(seconds)
    hours, rest = divmod(value, Decimal(3600))
    minutes, secs = divmod(rest, Decimal(60))
    if hours:
        return f"{int(hours)}:{int(minutes):02d}:{secs:05.2f}"
    if minutes:
        return f"{int(minutes)}:{secs:05.2f}"
    return f"{secs:.2f}"


def is_false_start(reaction: Decimal | None) -> bool:
    return reaction is not None and Decimal(0) < reaction < FALSE_START_BELOW


def wind_not_for_records(wind: Decimal | None) -> bool:
    """Попутный ветер больше +2,0: результат помечается «*»."""
    return wind is not None and wind > WIND_LIMIT


@dataclass
class Ranked:
    key: object
    place: int | None
    value: object = None


def rank_track(items: list[tuple[object, Decimal | None]]) -> list[Ranked]:
    """(ключ, время в секундах или None для DNF/DNS/DQ). Места по фотофинишу: по нераскруглённому времени,
    раскруглённое одинаковое время не даёт одно место. Без результата места нет."""
    timed = sorted((i for i in items if i[1] is not None), key=lambda i: i[1])
    ranked = [Ranked(key, n, value) for n, (key, value) in enumerate(timed, 1)]
    ranked += [Ranked(key, None, None) for key, value in items if value is None]
    return ranked


def rank_horizontal(items: list[tuple[object, list[Decimal]]]) -> list[Ranked]:
    """(ключ, зачётные попытки). Лучшая попытка, при равенстве следующая лучшая и так далее.
    Полностью совпавшие результаты делят место, следующее место пропускается."""
    keyed = [(key, sorted(marks, reverse=True)) for key, marks in items]
    with_marks = sorted((k for k in keyed if k[1]), key=lambda k: k[1], reverse=True)
    ranked: list[Ranked] = []
    for n, (key, marks) in enumerate(with_marks, 1):
        place = ranked[-1].place if ranked and ranked[-1].value == marks else n
        ranked.append(Ranked(key, place, marks))
    ranked += [Ranked(key, None, None) for key, marks in keyed if not marks]
    return ranked


@dataclass
class HeightRecord:
    """Попытки спортсмена в вертикальных прыжках: по высотам строка из O, X, - (пропуск)."""
    attempts: dict[Decimal, str] = field(default_factory=dict)

    def best(self) -> Decimal | None:
        cleared = [h for h, a in self.attempts.items() if a.endswith("O")]
        return max(cleared) if cleared else None

    def failures_at_best(self) -> int:
        best = self.best()
        return self.attempts[best].count("X") if best is not None else 0

    def failures_total(self) -> int:
        best = self.best()
        if best is None:
            return sum(a.count("X") for a in self.attempts.values())
        return sum(a.count("X") for h, a in self.attempts.items() if h <= best)


def rank_vertical(items: list[tuple[object, HeightRecord]]) -> list[Ranked]:
    """Высота, затем меньше попыток на ней, затем меньше неудач за соревнование. Остальное равенство."""

    def sort_key(record: HeightRecord):
        return (-record.best(), record.failures_at_best(), record.failures_total())

    cleared = sorted((i for i in items if i[1].best() is not None), key=lambda i: sort_key(i[1]))
    ranked: list[Ranked] = []
    for n, (key, record) in enumerate(cleared, 1):
        same = ranked and sort_key(ranked[-1].value) == sort_key(record)
        ranked.append(Ranked(key, ranked[-1].place if same else n, record))
    ranked += [Ranked(key, None, record) for key, record in items if record.best() is None]
    return ranked
