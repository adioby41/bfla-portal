"""Тестовое соревнование по Открытому чемпионату РБ в помещении 2026 (Могилёв).

Программа из расписания v4, спортсмены и виды из итоговых протоколов (docs/sources/test_chrb_2026.json,
собран tools/parse_chrb_protocols.py). Команды получают предварительные заявки: отправлены, строки ждут решения секретаря.
Даты сдвинуты на 2027 год, чтобы приём заявок оставался открыт. Команду можно запускать повторно: уже созданное не дублируется.
"""

import json
from datetime import date, datetime, timedelta
from decimal import Decimal
from pathlib import Path

from django.conf import settings
from django.core.files import File
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from apps.accounts.models import Organization, Region
from apps.athletes.models import Athlete, AthleteDocument
from apps.competitions.models import AgeGroup, Competition, CompetitionEvent, Discipline, Venue
from apps.entries.models import Entry, EntryRow
from apps.competitions.services.results import format_result
from apps.entries.services.checks import entry_issues, event_spec, personal_best, season_best, seed_value
from apps.entries.services.validation import parse_result

NAME = "ТЕСТ. Открытый чемпионат РБ в помещении 2026"
DAY1, DAY2 = date(2027, 2, 20), date(2027, 2, 21)
SOURCES = Path(settings.BASE_DIR) / "docs" / "sources"

# (день, время, код дисциплины, пол) — старт первого раунда по расписанию v4
PROGRAM = [
    (1, "09:10", "run-400-sh", "M"), (1, "10:00", "walk-10km", "M"), (1, "13:35", "steeple-3000", "M"),
    (1, "13:45", "high-jump", "M"), (1, "14:20", "run-60", "M"), (1, "14:30", "shot-put", "M"),
    (1, "15:03", "pole-vault", "M"), (1, "15:18", "long-jump", "M"), (1, "15:30", "run-1500-sh", "M"),
    (1, "09:35", "run-400-sh", "F"), (1, "10:50", "walk-10km", "F"), (1, "13:30", "triple-jump", "F"),
    (1, "13:55", "steeple-3000", "F"), (1, "14:40", "run-60", "F"), (1, "15:50", "run-1500-sh", "F"),
    (2, "11:25", "run-200-sh", "M"), (2, "12:05", "hurdles-60", "M"), (2, "12:35", "run-800-sh", "M"),
    (2, "14:00", "triple-jump", "M"), (2, "14:10", "run-3000-sh", "M"), (2, "14:50", "relay-4x400-sh", "M"),
    (2, "11:00", "run-200-sh", "F"), (2, "11:50", "hurdles-60", "F"), (2, "12:00", "long-jump", "F"),
    (2, "12:10", "pole-vault", "F"), (2, "12:20", "run-800-sh", "F"), (2, "13:00", "shot-put", "F"),
    (2, "13:45", "high-jump", "F"), (2, "13:55", "run-3000-sh", "F"), (2, "14:35", "relay-4x400-sh", "F"),
]


PARTICIPATION = {"к": "k", "л": "l", "в/к": "vk"}  # в протоколах кириллица, в базе латинские коды


RESULT_CODES = ("result_missing", "result_format", "result_range", "better_than_pb")
LIMIT_CODES = ("team_limit", "athlete_limit", "relay_limit")


def _stand_in_seed(row: EntryRow) -> tuple[str, Decimal | None]:
    """Заявочный для тестовой строки без своего: SB, иначе PB, иначе типичный результат вида (у женщин слабее)."""
    sb = season_best(row.athlete, row.event)
    if sb:
        return sb.result, sb.value
    pb = personal_best(row.athlete, row.event)
    if pb:
        return pb.result, pb.value
    spec = event_spec(row.event)
    value = parse_result(spec.example, row.event.discipline.unit)
    if row.event.sex == "F":
        value = value * (Decimal("1.12") if row.event.discipline.unit == "time" else Decimal("0.85"))
    value = min(max(value, spec.min_value or value), spec.max_value or value)
    return format_result(value, row.event.discipline.unit, spec), value


def repair_entries(comp: Competition) -> tuple[int, int]:
    """Тестовые заявки без красных ошибок: пустые и неверные заявочные заполняются, лишние «к» становятся «л».
    Так секретарь может пройти сценарий до окончательной заявки и старта. Возвращает (заявочных, участий)."""
    seeds = parts = 0
    for entry in comp.entries.all():
        for _ in range(3):                         # смена участия может открыть следующую ошибку лимита
            issues = entry_issues(entry)
            changed = False
            for row in entry.active_rows().select_related("athlete", "event__discipline", "event__competition"):
                codes = {i.code for i in issues.get(row.id, []) if i.level == "error"}
                if codes & set(RESULT_CODES) and not row.event.discipline.is_relay:
                    row.seed_result, row.seed_value = _stand_in_seed(row)
                    row.seed_from_sb = False
                    row.save(update_fields=["seed_result", "seed_value", "seed_from_sb"])
                    seeds += 1
                    changed = True
                if codes & set(LIMIT_CODES) and row.participation == EntryRow.Participation.TEAM:
                    row.participation = EntryRow.Participation.PERSONAL
                    row.save(update_fields=["participation"])
                    parts += 1
                    changed = True
                    break                              # лимиты пересчитываются после каждой правки
            if not changed:
                break
    return seeds, parts


def _split_name(full: str) -> tuple[str, str]:
    last, _, first = full.partition(" ")
    return last, first


class Command(BaseCommand):
    help = "Создаёт тестовое соревнование ЧРБ в помещении 2026: программа, файлы, спортсмены и предварительные заявки"

    def add_arguments(self, parser):
        parser.add_argument("--name", default=NAME, help="Название соревнования (по умолчанию «%s»)" % NAME)
        parser.add_argument("--repair", action="store_true",
                            help="Только починить заявки уже созданного соревнования: заявочные и лишние «к»")

    @transaction.atomic
    def handle(self, *args, **options):
        name = options["name"]
        if options["repair"]:
            comp = Competition.objects.filter(name=name).first()
            if comp is None:
                raise CommandError(f"Нет соревнования «{name}»")
            seeds, parts = repair_entries(comp)
            self.stdout.write(self.style.SUCCESS(
                f"Починено: {comp} · заявочных {seeds}, «к» → «л» {parts}"))
            return
        data = json.loads((SOURCES / "test_chrb_2026.json").read_text(encoding="utf-8"))["athletes"]
        tz = timezone.get_current_timezone()
        comp, created = Competition.objects.get_or_create(name=name, defaults={
            "level": Competition.Level.CHAMPIONSHIP, "season": Competition.Season.INDOOR, "city": "Могилев",
            "venue": "СК «Олимпиец», ул. 30 лет Победы, 1а", "start_date": DAY1, "end_date": DAY2,
            "entries_open_at": timezone.now(), "entries_deadline": datetime(2027, 2, 15, 18, 0, tzinfo=tz),
            "published": True, "team_scoring": True, "bib_from": 1, "bib_to": 400,
            "contacts": "Тестовое соревнование по материалам ЧРБ в помещении 2026 (Могилёв, 19–21 февраля 2026).\n"
                        "Заявки: zayavkabfla@gmail.com",
        })
        if comp.arena_id is None:
            comp.arena, _ = Venue.objects.get_or_create(name="СК «Олимпиец»", defaults={
                "city": "Могилев", "kind": "indoor", "lanes": 8, "straight_lanes": 8, "oval_lanes": 4})
            comp.save(update_fields=["arena"])
        for field, name, path in (("image", "cover.jpg", "test_chrb/cover.jpg"), ("protocol_logo", "logo.png", "test_chrb/protocol_logo.png"),
                                  ("partners_image", "partners.png", "test_chrb/partners.png"), ("rules_file", "reglament.pdf", "test_chrb/reglament.pdf"),
                                  ("schedule_file", "raspisanie.pdf", "test_chrb/schedule.pdf")):
            if not getattr(comp, field):
                with open(SOURCES / path, "rb") as f:
                    getattr(comp, field).save(name, File(f), save=True)

        group, _ = AgeGroup.objects.get_or_create(competition=comp, category="SEN", defaults={"birth_year_to": 2008})
        events = {}
        for day, hhmm, code, sex in PROGRAM:
            hour, minute = map(int, hhmm.split(":"))
            start = datetime.combine(DAY1 if day == 1 else DAY2, datetime.min.time().replace(hour=hour, minute=minute), tzinfo=tz)
            events[(code, sex)], _ = CompetitionEvent.objects.get_or_create(
                competition=comp, discipline=Discipline.objects.get(code=code), age_group=group, sex=sex,
                defaults={"start_at": start})

        regions = {r.name: r for r in Region.objects.all()}
        entries: dict[int, Entry] = {}
        made_athletes = made_rows = 0
        for item in data:
            last, first = _split_name(item["name"])
            day, month, year = map(int, item["dob"].split("."))
            birth = date(year, month, day)
            names = item["aff"].split("-")
            primary = regions.get(names[0]) or regions.setdefault(
                names[0], Region.objects.create(name=names[0], kind=Region.Kind.COUNTRY))
            athlete = Athlete.objects.filter(last_name=last, first_name=first, birth_date=birth).first()
            if athlete is None:
                athlete = Athlete.objects.create(
                    last_name=last, first_name=first, sex=item["sex"], birth_date=birth, region=primary,
                    region2=regions[names[1]] if len(names) > 1 else None,
                    region2_until=date(2027, 12, 31) if len(names) > 1 else None,
                    citizenship=primary if primary.kind == Region.Kind.COUNTRY else None)
                made_athletes += 1
                kinds = ("rusada", "insurance") if primary.kind == Region.Kind.COUNTRY else ("license", "nada")
                for kind in kinds:
                    AthleteDocument.objects.create(athlete=athlete, kind=kind, issued_on=date(2026, 1, 1),
                                                   valid_until=date(2027, 12, 31))
            if primary.kind == Region.Kind.COUNTRY:
                org, _ = Organization.objects.get_or_create(name=primary.name, defaults={"kind": "foreign", "region": primary})
            else:
                org = Organization.objects.get(name=primary.name if primary.name == "г.Минск" else f"{primary.name} область")
            if item["events"] and org.pk not in entries:
                entries[org.pk], _ = Entry.objects.get_or_create(competition=comp, organization=org, defaults={
                    "status": Entry.Status.SUBMITTED, "submitted_at": timezone.now()})
            for code, ev in item["events"].items():
                event = events.get((code, item["sex"]))
                if event is None:
                    continue
                seed = ev["seed"] or ""
                _, row_created = EntryRow.objects.get_or_create(
                    entry=entries[org.pk], athlete=athlete, event=event,
                    defaults={"participation": PARTICIPATION.get(ev["part"], "k"), "status": EntryRow.Status.PENDING, "seed_result": seed,
                              "seed_value": seed_value(seed, event.discipline.unit) if seed else None})
                made_rows += row_created
        seeds, parts = repair_entries(comp)
        self.stdout.write(self.style.SUCCESS(
            f"Починено заявочных {seeds}, «к» → «л» {parts}. "
            f"{'Создано' if created else 'Обновлено'}: {comp} · видов {comp.events.count()}, "
            f"новых спортсменов {made_athletes}, заявок {len(entries)}, строк {made_rows}"))
