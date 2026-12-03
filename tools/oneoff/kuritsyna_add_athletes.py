# Обращение 03.12.2026: добавить тренера Курицыну Ю.В. (Coach 265) текущим. Старые тренеры остаются.
# Спортсмен ищется по фамилии, имени, году рождения и г.Минск; если найден не ровно один, пропускается.
from django.db import transaction

from apps.athletes.models import Athlete, Coach

DRY = True
PEOPLE = [("Прихач", "Анастасия", 2012), ("Тылиндус", "Адриан", 2013)]

with transaction.atomic():
    k = Coach.objects.get(pk=265, last_name="Курицына")
    for last, first, year in PEOPLE:
        found = list(Athlete.objects.filter(last_name__iexact=last, first_name__iexact=first, birth_date__year=year))
        print("ИЩУ", last, first, year, "найдено:", [(a.pk, str(a.region)) for a in found])
        if len(found) != 1:
            print("  ПРОПУСК")
            continue
        a = found[0]
        print("  БЫЛО", a.pk, repr(a.coaches_text), [str(c) for c in a.coaches.all()], [str(c) for c in a.current_coaches.all()])
        a.coaches.add(k)
        a.current_coaches.add(k)
        if "Курицына" not in a.coaches_text:
            a.coaches_text = ", ".join(p for p in (a.coaches_text, str(k)) if p)[:255]
            a.save(update_fields=["coaches_text"])
        print("  СТАЛО", a.pk, repr(a.coaches_text), [str(c) for c in a.coaches.all()], [str(c) for c in a.current_coaches.all()])
    if DRY:
        transaction.set_rollback(True)
        print("ПРОБНЫЙ ПРОГОН: ничего не записано")
