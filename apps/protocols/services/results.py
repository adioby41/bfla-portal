"""Чистые правила результатов: округление времени, фальстарт, ветер, места с учётом равенства.

Правила World Athletics: время округляется вверх до 0,01; реакция меньше 0,100 — фальстарт;
ветер больше +2,0 — результат не идёт в рекорды и ЛР; в горизонтальных прыжках и метаниях равенство
по следующей лучшей попытке, в вертикальных по попыткам."""

import re
from dataclasses import dataclass, field
from decimal import ROUND_CEILING, Decimal

FALSE_START_BELOW = Decimal("0.100")
WIND_LIMIT = Decimal("2.0")


HUNDREDTH, TENTH, SECOND = Decimal("0.01"), Decimal("0.1"), Decimal(1)
STADIUM_LIMIT_M = 10000  # дистанции стадиона до 10 000 м включительно пишутся с сотыми


def is_road(group: str, distance_m: int | None) -> bool:
    """Вне стадиона: ходьба по шоссе (20 км и дальше). Остальные виды программы идут на стадионе или в манеже."""
    return group == "walk" and bool(distance_m) and distance_m > STADIUM_LIMIT_M


def time_step(group: str = "run", distance_m: int | None = None, manual: bool = False) -> Decimal:
    """Точность записи времени (Правило 9 WA): шаг, до которого время округляется вверх.

    Автоматический хронометраж: стадион до 10 000 м 0,01 с, дальше 0,1 с, вне стадиона 1 с.
    Ручной: на стадионе 0,1 с, вне стадиона 1 с. Транспондеры вне стадиона: 1 с."""
    if is_road(group, distance_m):
        return SECOND
    if manual:
        return TENTH
    if distance_m and distance_m > STADIUM_LIMIT_M:
        return TENTH
    return HUNDREDTH


def round_time_up(seconds: Decimal, step: Decimal = HUNDREDTH) -> Decimal:
    """10.391 → 10.40; 10.390 → 10.39; 10.11 при шаге 0,1 → 10.2; 2:09:44.3 при шаге 1 → 2:09:45."""
    return (seconds / step).to_integral_value(rounding=ROUND_CEILING) * step


def split_by_thousandths(times: dict) -> set:
    """Кому показывать тысячные: время одинаковое в сотых (вверх), но разное в тысячных — 8.123 и 8.124 оба 8.13,
    место решают тысячные, и они печатаются (WA). {ключ: секунды} → ключи с таким равенством."""
    groups: dict[Decimal, set] = {}
    for key, seconds in times.items():
        if seconds is not None:
            groups.setdefault(round_time_up(seconds), set()).add(key)
    out = set()
    for keys in groups.values():
        if len({times[k] for k in keys}) > 1:
            out |= keys
    return out


def format_time(seconds: Decimal, step: Decimal = HUNDREDTH) -> str:
    """10.39 → «10.39», 1760.86 → «29:20.86», 3723.45 → «1:02:03.45»; с шагом 0,1: «59:26.4»; с шагом 1: «2:09:45»."""
    value = round_time_up(seconds, step)
    hours, rest = divmod(value, Decimal(3600))
    minutes, secs = divmod(rest, Decimal(60))
    if step >= SECOND:
        s = f"{int(secs):02d}" if (hours or minutes) else f"{int(secs)}"
    elif step >= TENTH:
        s = f"{secs:04.1f}" if (hours or minutes) else f"{secs:.1f}"
    elif step < HUNDREDTH:                                   # тысячные, введённые вручную: 7.231
        s = f"{secs:06.3f}" if (hours or minutes) else f"{secs:.3f}"
    else:
        s = f"{secs:05.2f}" if (hours or minutes) else f"{secs:.2f}"
    if hours:
        return f"{int(hours)}:{int(minutes):02d}:{s}"
    if minutes:
        return f"{int(minutes)}:{s}"
    return s


def round_wind(wind: Decimal) -> Decimal:
    """Ветер округляется до десятой вверх, в сторону плюса: +2.03 → +2.1, -2.03 → -2.0."""
    return wind.quantize(TENTH, rounding=ROUND_CEILING)


def is_false_start(reaction: Decimal | None) -> bool:
    return reaction is not None and Decimal(0) < reaction < FALSE_START_BELOW


def wind_not_for_records(wind: Decimal | None) -> bool:
    """Попутный ветер больше +2,0: результат помечается «*»."""
    return wind is not None and wind > WIND_LIMIT


def wind_affects(group: str, distance_m: int | None) -> bool:
    """Вид, где попутный ветер влияет на рекорды и разряды (World Athletics): спринт до 200 м,
    барьеры до 110 м, эстафета 4×100 м и горизонтальные прыжки."""
    if group == "jump_h":
        return True
    if group == "run":
        return distance_m is not None and distance_m <= 200
    if group == "hurdles":
        return distance_m is not None and distance_m <= 110
    if group == "relay":
        return distance_m == 400
    return False


@dataclass
class Ranked:
    key: object
    place: int | None
    value: object = None


def rank_track(items: list[tuple[object, Decimal | None]]) -> list[Ranked]:
    """(ключ, время в секундах или None для DNF/DNS/DQ). Места по фотофинишу: по нераскруглённому времени,
    с тысячными раскруглённое одинаковое время не даёт одно место. Если тысячные не пришли и время в точности
    равное, место общее, следующее пропускается (Дима, 21.12.2026). Без результата места нет."""
    timed = sorted((i for i in items if i[1] is not None), key=lambda i: i[1])
    ranked: list[Ranked] = []
    for n, (key, value) in enumerate(timed, 1):
        place = ranked[-1].place if ranked and ranked[-1].value == value else n
        ranked.append(Ranked(key, place, value))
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


FINAL_EIGHT = 8


def final_eight(items: list[tuple[object, list[Decimal | None]]], size: int = FINAL_EIGHT) -> list | None:
    """Кто продолжает после трёх попыток в длине, тройном и метаниях, и в каком порядке (WA TR 25.6).

    items: (ключ, первые три попытки по порядку; None это заступ или пропуск) в стартовом порядке.
    Продолжают 8 лучших по трём попыткам; равные на 8-м месте (с учётом следующих лучших попыток) продолжают все.
    Спортсмен без зачётной попытки не продолжает. Порядок попыток 4-6 обратный занятым местам: худший первым.
    None, пока три попытки сделали не все."""
    if not items or any(len(marks) < 3 for _, marks in items):
        return None
    ranked = rank_horizontal([(key, [m for m in marks[:3] if m is not None]) for key, marks in items])
    placed = [r for r in ranked if r.place is not None]
    chosen = [r for r in placed if r.place <= size]
    start = {key: n for n, (key, _) in enumerate(items)}
    chosen.sort(key=lambda r: (-r.place, start[r.key]))
    return [r.key for r in chosen]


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


def parse_jump_off(text: str) -> list[tuple[Decimal, bool]]:
    """Перепрыжка за первое место: «2,10 X 2.08О» → [(2.10, False), (2.08, True)]. По одной попытке на высоте,
    в том порядке, как прыгали. Буквы O и X можно русские."""
    table = {"X": False, "Х": False, "O": True, "О": True}
    out = []
    for height, mark in re.findall(r"(\d+[.,]\d+)\s*([XxХхOoОо])", text or ""):
        out.append((Decimal(height.replace(",", ".")).quantize(Decimal("0.01")), table[mark.upper()]))
    return out


def format_jump_off(attempts: list[tuple[Decimal, bool]]) -> str:
    return " ".join(f"{h:.2f}{'O' if ok else 'X'}" for h, ok in attempts)


def rank_vertical(items: list[tuple[object, HeightRecord]], jump_offs: dict | None = None) -> list[Ranked]:
    """Высота, затем меньше попыток на ней, затем меньше неудач за соревнование. Остальное равенство.

    Равенство за первое место решает перепрыжка (TR 26.9), если она проводилась: jump_offs это попытки перепрыжки
    по ключу спортсмена. Попытки сравниваются по порядку: выше тот, кто взял высоту там, где соперник не взял.
    Без перепрыжки первое место остаётся разделённым. Остальные равные места перепрыжкой не решаются."""

    def sort_key(record: HeightRecord):
        return (-record.best(), record.failures_at_best(), record.failures_total())

    jump_offs = jump_offs or {}
    cleared = sorted((i for i in items if i[1].best() is not None), key=lambda i: sort_key(i[1]))
    top = [i for i in cleared if sort_key(i[1]) == sort_key(cleared[0][1])] if cleared else []
    length = max((len(jump_offs.get(key) or []) for key, _ in top), default=0)

    def off_key(item):
        tries = [ok for _, ok in jump_offs.get(item[0]) or []]
        return tuple(0 if n < len(tries) and tries[n] else 1 for n in range(length))

    if len(top) > 1 and length:
        cleared = sorted(top, key=off_key) + cleared[len(top):]       # сортировка устойчивая

    def full_key(item):
        return (sort_key(item[1]), off_key(item) if item in top else ())

    ranked: list[Ranked] = []
    previous = None
    for n, item in enumerate(cleared, 1):
        same = previous is not None and full_key(previous) == full_key(item)
        ranked.append(Ranked(item[0], ranked[-1].place if same else n, item[1]))
        previous = item
    ranked += [Ranked(key, None, record) for key, record in items if record.best() is None]
    return ranked
