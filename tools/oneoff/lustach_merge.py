# Обращение 03.12.2026: тренера «Лустач Т.И.» нет, это Лустач Т.Л. Ученики (и текущие) переходят к Т.Л.,
# в строке тренеров у спортсменов «Т.И.» правится на «Т.Л.», запись Т.И. удаляется.
import re

from django.db import transaction

from apps.athletes.models import Athlete, Coach
from apps.athletes.services.coach_tools import merge_coaches

DRY = True

with transaction.atomic():
    all_l = list(Coach.objects.filter(last_name__iexact="Лустач"))
    for c in all_l:
        print("COACH", c.pk, repr(c.last_name), repr(c.first_name), repr(c.middle_name), c.region, c.school,
              "уч:", c.athletes.count(), "тек:", c.current_athletes.count())
    bad = [c for c in all_l if c.first_name[:1] == "Т" and c.middle_name[:1] == "И"]
    good = [c for c in all_l if c.first_name[:1] == "Т" and c.middle_name[:1] == "Л"]
    assert len(bad) == 1 and len(good) == 1, "не однозначно"
    bad, good = bad[0], good[0]
    names = (good.first_name, good.middle_name)
    for a in Athlete.objects.filter(coaches=bad):
        print("  УЧЕНИК Т.И.:", a.pk, a, a.birth_date, repr(a.coaches_text), "текущий" if a.current_coaches.filter(pk=bad.pk).exists() else "")
    for a in Athlete.objects.filter(current_coaches=bad):
        a.current_coaches.add(good)
    for a in Athlete.objects.filter(coaches_text__iregex=r"Лустач\s*Т\.?\s*И\.?"):
        new = re.sub(r"Лустач\s*Т\.?\s*И\.?", "Лустач Т.Л.", a.coaches_text, flags=re.I)
        print("  ТЕКСТ", a.pk, repr(a.coaches_text), "->", repr(new))
        a.coaches_text = new
        a.save(update_fields=["coaches_text"])
    n = merge_coaches(good, [bad], first=names[0], middle=names[1])
    good.refresh_from_db()
    print("ИТОГ: объединено", n, "|", good.pk, str(good), "уч:", good.athletes.count(), "тек:", good.current_athletes.count(),
          "| Т.И. осталось:", Coach.objects.filter(pk=bad.pk).exists())
    if DRY:
        transaction.set_rollback(True)
        print("ПРОБНЫЙ ПРОГОН: ничего не записано")
