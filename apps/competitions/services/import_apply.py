"""Запись разобранных файлов мероприятий и программы в базу (общая для сайта и админки)."""

from datetime import datetime

from django.db import transaction
from django.utils import timezone

from ..models import AgeGroup, Competition, CompetitionEvent, Discipline
from . import import_excel


def discipline_names() -> dict[str, str]:
    """Название или короткое название в нижнем регистре → код дисциплины."""
    names = {}
    for d in Discipline.objects.all():
        names[d.name.lower()] = d.code
        if d.short_name:
            names.setdefault(d.short_name.lower(), d.code)
    return names


@transaction.atomic
def apply_competitions(rows: list[dict]) -> tuple[int, int]:
    """Совпадение по названию и дате начала обновляет соревнование. Возвращает (создано, обновлено)."""
    tz = timezone.get_current_timezone()
    created = updated = 0
    for row in rows:
        row = dict(row)
        for key in ("entries_open_at", "entries_deadline"):
            if isinstance(row[key], datetime) and timezone.is_naive(row[key]):
                row[key] = row[key].replace(tzinfo=tz)
        _, new = Competition.objects.update_or_create(name=row.pop("name"), start_date=row.pop("start_date"),
                                                      defaults=row)
        created += new
        updated += not new
    return created, updated


@transaction.atomic
def apply_program(competition: Competition, groups: list[dict], program: list[dict]) -> None:
    tz = timezone.get_current_timezone()
    by_cat = {}
    for g in groups:
        by_cat[g["category"]], _ = AgeGroup.objects.update_or_create(
            competition=competition, category=g["category"],
            defaults={"birth_year_from": g["birth_year_from"], "birth_year_to": g["birth_year_to"]})
    codes = {d.code: d for d in Discipline.objects.all()}
    # сначала первые круги и виды в один круг, потом следующие круги вида (полуфинал, финал, финал А и Б)
    ordered = sorted(program, key=lambda r: r.get("round", "") in ("semi", "final", "finalA", "finalB"))
    for row in ordered:
        start_at = datetime.combine(row["date"], row["time"], tzinfo=tz) if row["time"] else None
        round_key = row.get("round", "")
        lookup = dict(competition=competition, discipline=codes[row["discipline"]], age_group=by_cat[row["category"]],
                      sex=row["sex"])
        if round_key in ("semi", "final", "finalA", "finalB"):
            event = CompetitionEvent.objects.filter(**lookup).first()
            if event is None or row["time"] is None:
                continue                                   # круг без первого круга или без времени пропускается
            plan = [p for p in (event.round_plan or []) if p.get("dest") != round_key]
            plan.append({"dest": round_key, "day": row["date"].isoformat(), "time": row["time"].strftime("%H:%M")})
            event.round_plan = plan
            event.multi_round = True
            event.save(update_fields=["round_plan", "multi_round"])
            continue
        defaults = {"start_at": start_at, "team_limit": row["team_limit"], "standard": row["standard"]}
        if round_key == "heats":
            defaults["multi_round"] = True
        CompetitionEvent.objects.update_or_create(defaults=defaults, **lookup)


def program_template() -> bytes:
    return import_excel.program_template(list(Discipline.objects.values_list("name", flat=True)))
