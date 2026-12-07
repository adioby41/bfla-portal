# Две карточки для составов НК (Дима 07.12.2026: оба мужчины, Брестская), и их включения в составы.
from datetime import date

from django.db import transaction

from apps.accounts.models import Region
from apps.athletes.models import Athlete, NationalTeamEntry

DRY = True
region = Region.objects.get(name__istartswith="Брестск")
print("Регион:", region.pk, region.name)
PEOPLE = [
    ("Кравченя", "Андрей", "Сергеевич", date(1986, 1, 4),
     [(2020, "Национальная команда (основной состав)"), (2021, "Национальная команда (переменный состав)")]),
    ("Литвинов", "Алексей", "Евгеньевич", date(2005, 6, 17),
     [(2021, "Сборная команда - резервный состав (переменный)"), (2022, "Сборная команда - резервный состав (переменный)")]),
]
with transaction.atomic():
    for last, first, mid, dob, rows in PEOPLE:
        same = Athlete.objects.filter(last_name__iexact=last, first_name__iexact=first, birth_date=dob)
        if same.exists():
            a = same.first()
            print("Уже есть:", a.pk)
        else:
            a = Athlete.objects.create(last_name=last, first_name=first, middle_name=mid, sex="M", birth_date=dob, region=region)
            print("Создана карточка №", a.pk, last, first, mid, dob)
        for y, sec in rows:
            NationalTeamEntry.objects.update_or_create(athlete=a, year=y, defaults={"section": sec})
            print("   ", y, sec)
    print("НК 2020–2022:", {y: NationalTeamEntry.objects.filter(year=y).count() for y in (2020, 2021, 2022)})
    if DRY:
        transaction.set_rollback(True)
        print("ПРОБНЫЙ ПРОГОН: ничего не записано")
