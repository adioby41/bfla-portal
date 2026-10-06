"""Запись разобранных спортсменов в базу."""

from dataclasses import dataclass, field

from django.db import transaction

from apps.accounts.models import Organization, Region
from apps.competitions.models import Discipline

from ..models import Athlete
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


def _department(name: str, country: Region | None) -> Organization | None:
    if not name:
        return None
    org = Organization.objects.filter(name=name).first()
    if org is None:
        kind = Organization.Kind.FOREIGN if country else Organization.Kind.DEPARTMENT
        org = Organization.objects.create(name=name, kind=kind, region=country)
    return org


@transaction.atomic
def import_athletes(parsed: list[ParsedAthlete]) -> ImportStats:
    """Новых создаёт. У найденных дополняет пустые поля и основные дисциплины, заполненное не трогает."""
    stats = ImportStats()
    disciplines = {d.short_name: d for d in Discipline.objects.exclude(short_name="")}

    for item in parsed:
        foreign = item.is_foreign
        region = _region(item.region, foreign)
        region2 = _region(item.region2, foreign) if item.region2 else None
        department = _department(item.department, region if foreign else None)
        values = {
            "last_name_lat": item.last_name_lat,
            "first_name_lat": item.first_name_lat,
            "sex": item.sex,
            "region": region,
            "region2": region2,
            "department": department,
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

