# Тестовое соревнование для прогона портал ↔ Lynx/FieldLynx/VeriLynx ↔ Сборщик LIMIT (Дима, 14.12.2026).
# Соревнование «тестовое» (is_test): старты не попадают в карточки, участники без карточки не идут в базу.
# Участники вымышленные (участники без карточки), стартовые сразу с забегами, дорожками и порядком в секторах.
# Повторный запуск ничего не дублирует. В пробном прогоне печатает файлы lynx.evt, которые получатся.
from datetime import date, datetime, timedelta
import random

from django.db import transaction
from django.utils import timezone

from apps.athletes.models import Athlete
from apps.competitions.models import AgeGroup, Competition, CompetitionEvent, Discipline, Venue
from apps.entries.services import open_start
from apps.protocols.services import start_lists

DRY = True

NAME = "ТЕСТ. Прогон Lynx и Сборщика LIMIT"
DAY = date(2026, 12, 15)
FILE_CODE = "TEST26"

MEN = [("Тестов", "Андрей"), ("Пробин", "Борис"), ("Проверкин", "Виктор"), ("Отладкин", "Глеб"),
       ("Прогонов", "Денис"), ("Стартов", "Егор"), ("Финишев", "Захар"), ("Секундов", "Игорь"),
       ("Замеров", "Кирилл"), ("Сигналов", "Лев"), ("Датчиков", "Максим"), ("Кадров", "Никита"),
       ("Линзов", "Олег"), ("Таймеров", "Павел"), ("Флажков", "Роман"), ("Рулеткин", "Семён")]
WOMEN = [("Тестова", "Анна"), ("Пробина", "Вера"), ("Проверкина", "Галина"), ("Отладкина", "Дарья"),
         ("Прогонова", "Ева"), ("Стартова", "Жанна"), ("Финишева", "Зоя"), ("Секундова", "Инна"),
         ("Замерова", "Кира"), ("Сигналова", "Лада")]
TEAMS = ["Брестская", "Витебская", "Гомельская", "Гродненская", "г.Минск", "Минская", "Могилевская"]

# (время, код, пол, кого берём из списка, забеги: число человек в каждом забеге / None — технический вид)
PROGRAM = [
    ("10:00", "run-60", "M", MEN[:16], [8, 8]),
    ("10:00", "long-jump", "M", MEN[:8], None),
    ("10:15", "run-60", "F", WOMEN[:6], [6]),
    ("10:30", "high-jump", "M", MEN[8:14], None),
    ("10:40", "hurdles-60", "M", MEN[2:8], [6]),
    ("11:00", "run-400-sh", "M", MEN[10:14], [4]),
    ("11:00", "shot-put", "M", MEN[8:16], None),
    ("11:15", "run-800-sh", "F", WOMEN[:6], [6]),
    ("11:30", "triple-jump", "F", WOMEN[4:10], None),
    ("11:30", "pole-vault", "F", WOMEN[:5], None),
]

rng = random.Random(1512)
existing_tests = list(Competition.objects.filter(is_test=True).values_list("pk", "name", "start_date", "published"))
print("уже есть тестовые соревнования:", existing_tests or "нет")

# вымышленные фамилии не должны совпасть с настоящими спортсменами
real = Athlete.objects.exclude(status=Athlete.Status.GUEST).filter(
    last_name__in=[l for l, _ in MEN + WOMEN]).values_list("last_name", "first_name", "birth_date")
print("совпадения фамилий с базой (должно быть пусто):", list(real))

with transaction.atomic():
    arena = Venue.objects.filter(name="РЦОП по лёгкой атлетике").first()
    tz = timezone.get_current_timezone()
    c, made = Competition.objects.update_or_create(name=NAME, defaults=dict(
        level=Competition.Level.OTHER, season=Competition.Season.INDOOR, city="Минск",
        venue="РЦОП по лёгкой атлетике", arena=arena, start_date=DAY, end_date=DAY,
        entries_deadline=datetime(2026, 12, 14, 18, 0, tzinfo=tz), file_code=FILE_CODE,
        entries_mode=Competition.EntriesMode.OPEN, team_scoring=False, is_test=True, published=True,
        license_blocks=False, antidoping_blocks=False,
        contacts="Тестовое соревнование для прогона Lynx, FieldLynx, VeriLynx и Сборщика LIMIT. Участники вымышленные."))
    print("соревнование", c.pk, c.name, "создано" if made else "уже было", "| объект", arena)
    group, _ = AgeGroup.objects.get_or_create(competition=c, category=AgeGroup.Category.SEN)

    people = {}
    bib = 901
    for sex, pool in (("M", MEN), ("F", WOMEN)):
        for i, (last, first) in enumerate(pool):
            a = Athlete.objects.filter(status=Athlete.Status.GUEST, last_name=last, first_name=first, sex=sex).first()
            if a is None:
                a = Athlete.objects.create(
                    last_name=last, first_name=first, sex=sex, status=Athlete.Status.GUEST,
                    region=open_start.guest_region(),
                    birth_date=date(rng.randint(1996, 2007), rng.randint(1, 12), rng.randint(1, 28)))
            people[(last, first)] = (a, bib, TEAMS[i % len(TEAMS)])
            bib += 1

    for hhmm, code, sex, who, heats in PROGRAM:
        d = Discipline.objects.filter(code=code).first()
        if d is None:
            print("  !! нет дисциплины", code)
            continue
        h, m = map(int, hhmm.split(":"))
        ev, made = CompetitionEvent.objects.update_or_create(
            competition=c, discipline=d, age_group=group, sex=sex,
            defaults={"start_at": datetime(DAY.year, DAY.month, DAY.day, h, m, tzinfo=tz)})
        if ev.heats.exists():
            print("  =", hhmm, ev.short_label, "старт уже есть")
            continue
        order = list(who)
        rng.shuffle(order)
        if heats is None:                          # сектор: один поток, порядок выступления
            for (last, first) in order:
                a, b, team = people[(last, first)]
                open_start.add_participant(ev, a, team=team, bib=b, heat=1)
        else:
            k = 0
            for n, size in enumerate(heats, start=1):
                first_lane = 1 if size >= 8 else max(1, (8 - size) // 2 + 1)
                if code == "run-400-sh":
                    first_lane = 1               # по виражу 4 дорожки
                for j in range(size):
                    a, b, team = people[order[k]]
                    k += 1
                    lane = j + 1 if code == "run-800-sh" else first_lane + j
                    open_start.add_participant(ev, a, team=team, bib=b, heat=n, lane=lane)
        print("  +", hhmm, ev.short_label, "| участников", ev.entry_rows.count(), "| забегов", ev.heats.count())

    start_lists.number_events(c)
    c.refresh_from_db()
    print("ИТОГО: соревнование", c.pk, "| видов", c.events.count(), "| стартовые опубликованы", c.start_published_at,
          "| режим", c.entries_mode, "| тестовое", c.is_test)
    for kind in ("track", "field"):
        text = start_lists.competition_evt(c, kind=kind)
        print(f"\n----- lynx.evt kind={kind} -----\n{text}")
    print(f"\nСкачать: /competitions/{c.pk}/start/lynx.evt?kind=track | ?kind=field | ?kind=verilynx")
    if DRY:
        transaction.set_rollback(True)
        print("ПРОБНЫЙ ПРОГОН: ничего не записано")
