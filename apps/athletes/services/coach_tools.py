"""Тренеры: поиск подходящего в справочнике, похожие и объединение дублей."""

from collections import defaultdict

from django.db import transaction
from django.db.models import Count

from ..models import Athlete, Coach
from .coaches import fuller, names_compatible


def find_matching(last: str, first: str, middle: str) -> Coach | None:
    """Тренер из справочника для записи «Фамилия И.О.» или «Фамилия Имя Отчество».
    Точное совпадение, иначе единственный совместимый. Несколько совместимых: не угадываем."""
    candidates = [c for c in Coach.objects.filter(last_name=last)
                  if names_compatible(c.first_name, c.middle_name, first, middle)]
    exact = [c for c in candidates if c.first_name == first and c.middle_name == middle]
    if exact:
        return exact[0]
    if first and len(candidates) == 1:
        return candidates[0]
    return None


def upgrade_names(coach: Coach, first: str, middle: str) -> None:
    """Инициалы в справочнике заменяем полным именем, когда оно пришло."""
    new_first, new_middle = fuller(coach.first_name, first), fuller(coach.middle_name, middle)
    if (new_first, new_middle) != (coach.first_name, coach.middle_name):
        coach.first_name, coach.middle_name = new_first, new_middle
        coach.save(update_fields=["first_name", "middle_name"])


def duplicate_groups() -> list[dict]:
    """Фамилии, у которых есть минимум два совместимых тренера: кандидаты на объединение.
    Тренеры с разными инициалами (Кунац Л.В. и Кунац Д.А.) вместе не показываются, пока нет третьего «без инициалов»."""
    coaches = list(Coach.objects.annotate(n_athletes=Count("athletes")).select_related("school")
                   .order_by("last_name", "first_name", "middle_name"))
    by_surname: dict[str, list[Coach]] = defaultdict(list)
    for coach in coaches:
        by_surname[coach.last_name.casefold()].append(coach)
    groups = []
    for same in by_surname.values():
        if len(same) < 2:
            continue
        has_pair = any(names_compatible(a.first_name, a.middle_name, b.first_name, b.middle_name)
                       for i, a in enumerate(same) for b in same[i + 1:])
        if has_pair:
            keep = max(same, key=lambda c: (len(c.first_name) + len(c.middle_name), c.n_athletes))
            groups.append({"surname": same[0].last_name, "coaches": same, "keep": keep})
    return groups


@transaction.atomic
def merge_coaches(keep: Coach, others, last: str = "", first: str = "", middle: str = "") -> int:
    """Все ученики остальных тренеров переходят к keep, пустые поля дополняются, лишние записи удаляются.
    Возвращает, сколько записей объединено. last/first/middle задают итоговое ФИО, если не пусты."""
    merged = 0
    for other in others:
        if other.pk == keep.pk:
            continue
        for athlete in Athlete.objects.filter(coaches=other):
            athlete.coaches.add(keep)
        if not keep.school_id and other.school_id:
            keep.school_id = other.school_id
        if not keep.region_id and other.region_id:
            keep.region_id = other.region_id
        if not keep.category and other.category:
            keep.category = other.category
        if not keep.birth_date and other.birth_date:
            keep.birth_date = other.birth_date
        keep.first_name = fuller(keep.first_name, other.first_name)
        keep.middle_name = fuller(keep.middle_name, other.middle_name)
        from apps.people.services.linking import absorb
        absorb(keep, other)
        other.delete()
        merged += 1
    if last.strip():
        keep.last_name = last.strip()
    if first.strip():
        keep.first_name = first.strip()
    if middle.strip():
        keep.middle_name = middle.strip()
    keep.save()
    return merged
