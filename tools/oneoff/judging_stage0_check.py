"""Этап 0 судейства: сколько людей свяжется само и сколько пар уйдёт в «Правки» на рабочей базе.
Только чтение: ничего не пишет (DRY не используется). Печатает только цифры, без ФИО.
Логика сравнения скопирована из apps/people/services/matching.py ветки judging (в рабочем коде её ещё нет)."""

DRY = True

import time
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import date

from apps.athletes.models import Athlete, Coach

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


t0 = time.time()
rows = [("athlete", Who(a.last_name, a.first_name, a.middle_name, a.birth_date))
        for a in Athlete.objects.only("last_name", "first_name", "middle_name", "birth_date")]
rows += [("coach", Who(c.last_name, c.first_name, c.middle_name, c.birth_date))
         for c in Coach.objects.only("last_name", "first_name", "middle_name", "birth_date")]
print(f"Спортсменов: {sum(r == 'athlete' for r, _ in rows)}, тренеров: {sum(r == 'coach' for r, _ in rows)}")
print(f"Тренеров с датой рождения: {sum(1 for r, w in rows if r == 'coach' and w.birth)}")

# Перенос: точное совпадение ключа даёт одну карточку
cards, by_key = [], {}
for role, w in rows:
    k = key(w)
    if k and k in by_key:
        cards[by_key[k]][1].append(role)
        continue
    cards.append((w, [role]))
    if k:
        by_key[k] = len(cards) - 1
mixed = sum(1 for _, roles in cards if "athlete" in roles and "coach" in roles)
print(f"Карточек людей: {len(cards)}")
print(f"  спортсмен и тренер связались сами: {mixed}")
print(f"  слились записи-дубли тренеров: {sum(1 for _, r in cards if r.count('coach') > 1)}")
print(f"  слились записи-дубли спортсменов: {sum(1 for _, r in cards if r.count('athlete') > 1)}")

# Очередь «Правки»: та же фамилия или та же дата рождения
by_last, by_birth = defaultdict(list), defaultdict(list)
for i, (w, _) in enumerate(cards):
    by_last[norm(w.last)].append(i)
    if w.birth:
        by_birth[w.birth].append(i)
pairs, reasons, kinds = set(), Counter(), Counter()
for groups in (by_last, by_birth):
    for ids in groups.values():
        if len(ids) > 400:
            continue
        for x in range(len(ids)):
            for y in range(x + 1, len(ids)):
                a, b = ids[x], ids[y]
                if (a, b) in pairs:
                    continue
                r = compare(cards[a][0], cards[b][0])
                if r and r not in (SAME, INITIALS):
                    pairs.add((a, b))
                    reasons[r] += 1
                    ra, rb = set(cards[a][1]), set(cards[b][1])
                    kinds["спортсмен–тренер" if ra != rb else ("тренер–тренер" if "coach" in ra else
                                                               "спортсмен–спортсмен")] += 1
print(f"Пар в «Правках»: {len(pairs)}")
for r, n in reasons.most_common():
    print(f"  {r}: {n}")
for k, n in kinds.most_common():
    print(f"  {k}: {n}")
print(f"Посчитано за {time.time() - t0:.1f} с")
