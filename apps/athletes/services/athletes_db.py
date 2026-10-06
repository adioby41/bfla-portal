"""Запись разобранных спортсменов в базу."""

from dataclasses import dataclass, field

from django.db import transaction

from apps.accounts.models import Region
from apps.competitions.models import Discipline

from ..models import Athlete, Coach
from .coaches import split_coaches
from .entries_import import ParsedAthlete


@dataclass
class ImportStats:
    created: int = 0
    updated: int = 0
    unchanged: int = 0
    warnings: list[str] = field(default_factory=list)


def find_duplicate(last_name: str, first_name: str, birth_date) -> Athlete | None:
    """Дубль по ФИО и дате рождения, без учёта регистра."""
    # Регистр сравниваем в Python: SQLite не умеет iexact для кириллицы
    wanted = (last_name.strip().casefold(), first_name.strip().casefold())
    for athlete in Athlete.objects.filter(birth_date=birth_date):
        if (athlete.last_name.casefold(), athlete.first_name.casefold()) == wanted:
            return athlete
    return None


def _region(name: str, foreign: bool) -> Region:
    region = Region.objects.filter(name=name).first()
    if region is None:
        region = Region.objects.create(
            name=name, kind=Region.Kind.COUNTRY if foreign else Region.Kind.OBLAST, sort_order=500
        )
    return region


def link_coaches(athlete: Athlete) -> int:
    """Тренеры из строки «как в заявке» в справочник и к спортсмену. Возвращает число новых связей."""
    added = 0
    known = set(athlete.coaches.values_list("id", flat=True))
    linked_surnames = set(athlete.coaches.values_list("last_name", flat=True))
    for last, first, middle in split_coaches(athlete.coaches_text):
        if not first and last in linked_surnames:
            continue  # фамилия без инициалов: тренер с такой фамилией уже привязан
        coach = Coach.objects.filter(last_name=last, first_name=first, middle_name=middle).first()
        if coach is None and first:
            # В заявке инициалы, в справочнике полное имя: «Тихон И.Г.» = «Тихон Иван Григорьевич»
            coach = Coach.objects.filter(last_name=last, first_name__startswith=first,
                                         middle_name__startswith=middle).first()
        if coach is None and not first:
            # Фамилия без инициалов: если такой тренер в регионе один, это он
            same = list(Coach.objects.filter(last_name=last, region=athlete.region)[:2])
            coach = same[0] if len(same) == 1 else None
        if coach is None:
            coach = Coach.objects.create(last_name=last, first_name=first, middle_name=middle,
                                         region=athlete.region if athlete.region.kind != Region.Kind.COUNTRY else None)
        if coach.id not in known:
            athlete.coaches.add(coach)
            known.add(coach.id)
            linked_surnames.add(coach.last_name)
            added += 1
    return added


@transaction.atomic
def import_athletes(parsed: list[ParsedAthlete]) -> ImportStats:
    """Новых создаёт. У найденных дополняет пустые поля и основные дисциплины, заполненное не трогает."""
    stats = ImportStats()
    disciplines = {d.short_name: d for d in Discipline.objects.exclude(short_name="")}

    for item in parsed:
        foreign = item.is_foreign
        region = _region(item.region, foreign)
        region2 = _region(item.region2, foreign) if item.region2 else None
        values = {
            "last_name_lat": item.last_name_lat,
            "first_name_lat": item.first_name_lat,
            "sex": item.sex,
            "region": region,
            "region2": region2,
            "coaches_text": item.coaches_text[:255],
            "citizenship": region if foreign else None,
        }

        athlete = find_duplicate(item.last_name, item.first_name, item.birth_date)
        created = athlete is None
        changed = False
        if created:
            athlete = Athlete.objects.create(
                last_name=item.last_name, first_name=item.first_name, birth_date=item.birth_date, **values
            )
        else:
            for name, value in values.items():
                if value and not getattr(athlete, name):
                    setattr(athlete, name, value)
                    changed = True
            if changed:
                athlete.save()

        if link_coaches(athlete):
            changed = True

        known = set(athlete.main_disciplines.values_list("id", flat=True))
        for short in item.disciplines:
            discipline = disciplines.get(short)
            if discipline is None:
                stats.warnings.append(f"{athlete}: неизвестная дисциплина «{short}»")
            elif discipline.id not in known:
                athlete.main_disciplines.add(discipline)
                known.add(discipline.id)
                changed = True

        if created:
            stats.created += 1
        elif changed:
            stats.updated += 1
        else:
            stats.unchanged += 1

    return stats

