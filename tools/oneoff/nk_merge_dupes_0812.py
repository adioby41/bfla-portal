# Объединение двойных карточек спортсменов из составов НК 2010–2019 (Дима, 08.12.2026: «обьедени их»).
# Пары: у одного человека две карточки с одной датой рождения. Основная — где больше данных.
# После объединения дописываем недостающие годы NationalTeamEntry из списков.
# DRY = True — только отчёт.
from django.db import transaction

from apps.athletes.models import Athlete, NationalTeamEntry, NotSameAthlete, PersonalBest, ProtocolResult
from apps.athletes.services.merge import merge, MergeError
from apps.entries.models import EntryRow

DRY = True
FULL = {"НК основной": "Национальная команда (основной состав)",
        "Стажёрский постоянный": "Сборная команда - стажерский состав (постоянный)",
        "Стажёрский переменный": "Сборная команда - стажерский состав (переменный)",
        "Резервный постоянный": "Сборная команда - резервный состав (постоянный)"}
PAIRS = [
    ((29859, 54343), {2010: "Стажёрский переменный", 2012: "Стажёрский постоянный"}),
    ((53510, 27774), {2013: "НК основной", 2014: "НК основной"}),
    ((32229, 53892), {2013: "Резервный постоянный", 2014: "Резервный постоянный"}),
    ((45176, 35786), {2016: "Резервный постоянный", 2017: "Резервный постоянный", 2018: "Стажёрский переменный",
                      2019: "Стажёрский постоянный"}),
    ((38169, 28450), {2019: "НК основной"}),
]


def info(a):
    return (f"№{a.pk} {a.last_name} {a.first_name} {a.middle_name} {a.birth_date} пол {a.sex} {a.region} "
            f"статус {a.status} прежние «{a.former_names}» | протоколы {ProtocolResult.objects.filter(athlete=a).count()}, "
            f"заявки {EntryRow.objects.filter(athlete=a).count()}, ЛР {PersonalBest.objects.filter(athlete=a).count()}, "
            f"НК {dict(NationalTeamEntry.objects.filter(athlete=a).values_list('year', 'section'))}")


def weight(a):
    return (NationalTeamEntry.objects.filter(athlete=a).count() + ProtocolResult.objects.filter(athlete=a).count()
            + EntryRow.objects.filter(athlete=a).count() * 3, -a.pk)


with transaction.atomic():
    for (x, y), years in PAIRS:
        a, b = Athlete.objects.get(pk=x), Athlete.objects.get(pk=y)
        print("Пара:\n  ", info(a), "\n  ", info(b))
        if NotSameAthlete.objects.filter(first_id=min(x, y), second_id=max(x, y)).exists():
            print("  ! отмечены как разные люди — пропуск")
            continue
        if a.birth_date != b.birth_date or a.first_name.lower().replace("ё", "е") != b.first_name.lower().replace("ё", "е"):
            print("  ! дата рождения или имя различаются — пропуск")
            continue
        keep, other = (a, b) if weight(a) >= weight(b) else (b, a)
        # одинаковый год НК у обеих карточек: у второй удаляем, иначе merge упрётся в unique (athlete, year)
        dup_years = set(NationalTeamEntry.objects.filter(athlete=keep).values_list("year", flat=True))
        NationalTeamEntry.objects.filter(athlete=other, year__in=dup_years).delete()
        typo = keep.last_name.lower() != other.last_name.lower() and keep.sex == "M"
        try:
            merge(keep, other)
        except MergeError as e:
            print("  ! не объединено:", e)
            continue
        added = []
        for yr, sec in years.items():
            _, created = NationalTeamEntry.objects.get_or_create(athlete=keep, year=yr, defaults={"section": FULL[sec]})
            if created:
                added.append(yr)
        keep.refresh_from_db()
        print("  -> оставлена", info(keep), "| дописаны годы", added)
    if DRY:
        transaction.set_rollback(True)
        print("ПРОБНЫЙ ПРОГОН: ничего не записано")
