"""Разбор строки тренеров из заявки: «Кунац Л.В., Кунац Д.А.», «ДавыдькоС.Л,АртемьевЛ.А»,
«Чурило Андрей Викторович». Чистые функции без базы."""

import re

_SURNAME = r"[А-ЯЁ][а-яё]{2,}(?:-[А-ЯЁ][а-яё]{2,})?"
# Полное имя: Фамилия Имя Отчество. Отчество узнаём по окончанию, чтобы не спутать со второй фамилией
_FULL = rf"(?P<fs>{_SURNAME})\s+(?P<ff>[А-ЯЁ][а-яё]{{2,}})\s+(?P<fm>[А-ЯЁ][а-яё]*(?:вич|вна|ьич|ична))(?![а-яё])"
# Фамилия и необязательные инициалы
# Инициал: заглавная буква с точкой или не перед строчной (иначе «Давыдик» — не инициал «Д»)
_SHORT = rf"(?P<ss>{_SURNAME})\s*(?P<si>(?:[А-ЯЁ](?:\.|(?![а-яё]))\s*){{0,2}})"
_COACH = re.compile(f"{_FULL}|{_SHORT}")


def split_coaches(text: str) -> list[tuple[str, str, str]]:
    """Список (фамилия, имя или инициал, отчество или инициал) без повторов."""
    result: list[tuple[str, str, str]] = []
    for m in _COACH.finditer(text or ""):
        if m.group("fs"):
            item = (m.group("fs"), m.group("ff"), m.group("fm"))
        else:
            letters = re.findall(r"[А-ЯЁ]", m.group("si") or "")
            item = (m.group("ss"), letters[0] if letters else "", letters[1] if len(letters) > 1 else "")
        if item not in result:
            result.append(item)
    return result


def part_compatible(a: str, b: str) -> bool:
    """Имя или отчество совместимы: пусто, одна и та же буква-инициал или полное совпадение.
    «А» подходит к «Андрей», но «Андрей» не подходит к «Александр»."""
    a, b = a.strip(), b.strip()
    if not a or not b:
        return True
    if a[0].casefold() != b[0].casefold():
        return False
    return len(a) == 1 or len(b) == 1 or a.casefold() == b.casefold()


def names_compatible(first_a: str, middle_a: str, first_b: str, middle_b: str) -> bool:
    return part_compatible(first_a, first_b) and part_compatible(middle_a, middle_b)


def fuller(current: str, other: str) -> str:
    """Более полная запись имени: полное слово вместо инициала, если буквы совпадают."""
    if len(other) > len(current) and part_compatible(current, other):
        return other
    return current
