# Обращение 03.12.2026: Орловской Арине (pk 17933) добавить тренера Курицыну Ю.В. (Coach 265) как текущего.
# Чипизубов А.В. остаётся в списке тренеров.
from django.db import transaction

from apps.athletes.models import Athlete, Coach

DRY = True

with transaction.atomic():
    a = Athlete.objects.get(pk=17933, last_name="Орловская", first_name="Арина")
    k = Coach.objects.get(pk=265, last_name="Курицына")
    print("БЫЛО", repr(a.coaches_text), [str(c) for c in a.coaches.all()], [str(c) for c in a.current_coaches.all()])
    a.coaches.add(k)
    a.current_coaches.add(k)
    if "Курицына" not in a.coaches_text:
        a.coaches_text = ", ".join(p for p in (a.coaches_text, str(k)) if p)[:255]
        a.save(update_fields=["coaches_text"])
    print("СТАЛО", repr(a.coaches_text), [str(c) for c in a.coaches.all()], [str(c) for c in a.current_coaches.all()])
    if DRY:
        transaction.set_rollback(True)
        print("ПРОБНЫЙ ПРОГОН: ничего не записано")
