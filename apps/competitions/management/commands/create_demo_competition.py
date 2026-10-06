from datetime import date, datetime, time, timedelta

from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from apps.competitions.models import AgeGroup, Competition, CompetitionEvent, Discipline

NAME = "Чемпионат и первенство Республики Беларусь в помещении (тестовое)"

# Виды шорт-трека по дням: (код дисциплины, день 0-2)
PROGRAM = [
    ("run-60", 0), ("long-jump", 0), ("shot-put", 0), ("run-400-sh", 0), ("high-jump", 0),
    ("hurdles-60", 1), ("triple-jump", 1), ("run-1500-sh", 1), ("pole-vault", 1), ("run-200-sh", 1),
    ("run-800-sh", 2), ("run-3000-sh", 2),
]


class Command(BaseCommand):
    help = "Создаёт тестовое соревнование на шорт-треке с группами и программой (для проверки заявок)"

    @transaction.atomic
    def handle(self, *args, **options):
        start = date(2027, 1, 14)
        tz = timezone.get_current_timezone()
        competition, created = Competition.objects.update_or_create(
            name=NAME,
            defaults={
                "level": Competition.Level.CHAMPIONSHIP,
                "season": Competition.Season.INDOOR,
                "city": "Минск",
                "venue": "легкоатлетический манеж",
                "start_date": start,
                "end_date": start + timedelta(days=2),
                "entries_deadline": datetime(2027, 1, 12, 18, 0, tzinfo=tz),
                "contacts": "Тестовое соревнование для проверки портала.",
            },
        )
        groups = {
            "U18": AgeGroup.objects.get_or_create(competition=competition, category="U18",
                                                  defaults={"birth_year_from": 2010, "birth_year_to": 2011})[0],
            "U20": AgeGroup.objects.get_or_create(competition=competition, category="U20",
                                                  defaults={"birth_year_from": 2008, "birth_year_to": 2009})[0],
            "SEN": AgeGroup.objects.get_or_create(competition=competition, category="SEN",
                                                  defaults={"birth_year_to": 2007})[0],
        }
        n = 0
        for code, day in PROGRAM:
            discipline = Discipline.objects.get(code=code)
            for g_idx, group in enumerate(groups.values()):
                for s_idx, sex in enumerate(("F", "M")):
                    minutes = 10 * 60 + (n % 12) * 20
                    start_at = datetime.combine(start + timedelta(days=day), time(minutes // 60, minutes % 60),
                                                tzinfo=tz)
                    CompetitionEvent.objects.get_or_create(
                        competition=competition, discipline=discipline, age_group=group, sex=sex,
                        defaults={"start_at": start_at},
                    )
                    n += 1
        self.stdout.write(self.style.SUCCESS(
            f"{'Создано' if created else 'Обновлено'}: {competition} (видов в программе: {competition.events.count()})"
        ))
