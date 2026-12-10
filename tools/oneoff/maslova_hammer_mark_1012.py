"""Маслова Анастасия, молот 77.67 (07.05.2026): снаряд длиннее нормы — результат засчитан, но не рекорд (Дима, 10.12.2026).
Помечаем строку протокола пометкой снаряда, чтобы аналитика (СБ сезона, прогнозы, «Дорога к ЧМ и ОИ») не брала её
как взрослый молот. ЛР/СБ в карточке не трогаем: они из протоколов сами не пересчитываются."""
from django.db import transaction
from apps.athletes.models import ProtocolResult, PersonalBest, SeasonBest

DRY = True
LABEL = "молот длиннее нормы (не для рекордов)"

with transaction.atomic():
    qs = ProtocolResult.objects.filter(athlete__last_name="Маслова", athlete__first_name="Анастасия",
                                       discipline__code="hammer", result__in=["77.67", "77,67"])
    rows = list(qs.select_related("athlete"))
    for r in rows:
        print("НАЙДЕНО:", r.pk, r.athlete_id, r.athlete.birth_date, r.result, r.date, r.competition[:60], "снаряд:", repr(r.implement))
    assert len(rows) == 1, f"ожидалась 1 строка, найдено {len(rows)}"
    a = rows[0].athlete
    others = (ProtocolResult.objects.filter(athlete=a, discipline__code="hammer", date__year=2026)
              .exclude(pk=rows[0].pk).order_by("-value").values_list("result", "date", "competition")[:6])
    print("ОСТАЛЬНЫЕ 2026:", [(x[0], str(x[1]), x[2][:40]) for x in others])
    for m in (PersonalBest, SeasonBest):
        print(m.__name__, list(m.objects.filter(athlete=a, discipline__code="hammer").values_list("result", "date")))
    n = qs.update(implement=LABEL)
    print("ПОМЕЧЕНО:", n)
    if DRY:
        transaction.set_rollback(True)
        print("ПРОБНЫЙ ПРОГОН, ОТКАТ")
