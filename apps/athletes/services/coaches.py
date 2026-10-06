"""Разбор строки тренеров из заявки: «Кунац Л.В., Кунац Д.А.», «ДавыдькоС.Л,АртемьевЛ.А»."""

import re

# Фамилия (можно двойную через дефис), за ней необязательные инициалы
_COACH = re.compile(r"([А-ЯЁ][а-яё]{2,}(?:-[А-ЯЁ][а-яё]{2,})?)\s*((?:[А-ЯЁ]\.?\s*){0,2})")


def split_coaches(text: str) -> list[tuple[str, str, str]]:
    """Список (фамилия, первая буква имени, первая буква отчества) без повторов."""
    result: list[tuple[str, str, str]] = []
    for surname, initials in _COACH.findall(text or ""):
        letters = re.findall(r"[А-ЯЁ]", initials)
        item = (surname, letters[0] if letters else "", letters[1] if len(letters) > 1 else "")
        if item not in result:
            result.append(item)
    return result
