# Объединение Ермолаевой Владиславы (06.11.2013, Витебская) и карточки «Ермолаева Влада» #51389.
# Карточка Владиславы ищется по фамилии, имени и дате рождения: в файле разметки стояла чужая ссылка.
DRY = True

from datetime import date

from django.db import transaction

from apps.athletes.models import Athlete
from apps.athletes.services.merge import merge
from apps.athletes.services.protocol_results import rebuild_bests
from apps.athletes.services.wa_points import update_main_disciplines


class Rollback(Exception):
    pass


dob = date(2013, 11, 6)
other = Athlete.objects.get(pk=51389)
print("Убираем:", other.pk, other.last_name, other.first_name, other.birth_date, other.region, other.protocol_results.count())
assert (other.last_name, other.birth_date) == ("Ермолаева", dob), "карточка 51389 не та"
cands = list(Athlete.objects.filter(last_name__iexact="Ермолаева", birth_date=dob).exclude(pk=other.pk))
for a in cands:
    print("Кандидат:", a.pk, a.last_name, a.first_name, a.birth_date, a.region, a.protocol_results.count())
assert len(cands) == 1, "нужна ровно одна карточка Ермолаевой с этой датой, найдено %d" % len(cands)
keep = cands[0]
try:
    with transaction.atomic():
        merge(keep, other, typo=True)
        print("Объединено: %d <- 51389, результатов %d" % (keep.pk, keep.protocol_results.count()))
        print("ЛР/СБ:", dict(rebuild_bests([keep.pk])))
        print("Основные виды:", update_main_disciplines(Athlete.objects.filter(pk=keep.pk)))
        if DRY:
            raise Rollback
except Rollback:
    print("ПРОБНЫЙ ПРОГОН: изменения откачены, база не тронута.")
else:
    print("ЗАПИСАНО.")
