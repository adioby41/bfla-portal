"""Сравнение людей по ФИО и дате рождения. Чистые функции: без базы, на простых данных."""

from dataclasses import dataclass
from datetime import date

SAME = "same"
TYPO = "опечатка в ФИО"
NO_MIDDLE = "у одной записи нет отчества"
NO_DATE = "у одной записи нет даты рождения"
DATE = "дата рождения отличается"
INITIALS = "у одной записи только инициалы"


@dataclass(frozen=True)
class Who:
    last: str
    first: str
    middle: str
    birth: date | None


def norm(s: str) -> str:
    return (s or "").strip().lower().replace("ё", "е").replace("-", " ")


def key(w: Who) -> tuple | None:
    """Ключ точного совпадения. Без даты рождения или имени точного совпадения не бывает."""
    if not w.birth or len(norm(w.first)) < 2:
        return None
    return norm(w.last), norm(w.first), norm(w.middle), w.birth


def distance(a: str, b: str, limit: int = 2) -> int:
    """Расстояние Левенштейна с ранним выходом, больше limit не считаем."""
    if abs(len(a) - len(b)) > limit:
        return limit + 1
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        if min(cur) > limit:
            return limit + 1
        prev = cur
    return prev[-1]


def _date_close(a: date, b: date) -> bool:
    """Опечатка в дате: один день разницы, переставлены день и месяц, или одна цифра в году."""
    if abs((a - b).days) <= 1:
        return True
    if (a.day, a.month, a.year) == (b.month, b.day, b.year):
        return True
    return a.day == b.day and a.month == b.month and distance(str(a.year), str(b.year), 1) <= 1


def _initial_of(short: str, full: str) -> bool:
    return len(short) == 1 and full.startswith(short)


def compare(a: Who, b: Who) -> str | None:
    """SAME, если это точно один человек; причина, если похожи; None, если разные."""
    ka, kb = key(a), key(b)
    if ka and ka == kb:
        return SAME
    la, lb, fa, fb = norm(a.last), norm(b.last), norm(a.first), norm(b.first)
    ma, mb = norm(a.middle), norm(b.middle)
    if a.birth and b.birth and a.birth == b.birth:
        if la == lb and fa == fb and (not ma or not mb):
            return NO_MIDDLE
        if distance(la, lb) + distance(fa, fb) + distance(ma, mb) <= 2:
            return TYPO
        return None
    if la != lb:
        return None
    middle_ok = ma == mb or not ma or not mb or _initial_of(ma, mb) or _initial_of(mb, ma)
    if not middle_ok:
        return None
    if fa == fb:
        if not a.birth or not b.birth:
            return NO_DATE
        return DATE if _date_close(a.birth, b.birth) else None
    if (_initial_of(fa, fb) or _initial_of(fb, fa)) and (not a.birth or not b.birth):
        return INITIALS
    return None
