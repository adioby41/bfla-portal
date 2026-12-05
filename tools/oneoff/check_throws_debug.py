# Только чтение: результаты метаний нескольких спортсменов (снаряд в протоколах).
from apps.athletes.models import PersonalBest, ProtocolResult

DRY = True
for last, code in (("Автомонова", "shot-put"), ("Сидорович", "hammer"), ("Цыпак", "discus"), ("Зимин", "javelin"),
                   ("Кривоченко", "shot-put"), ("Гмызо", "hammer")):
    for p in PersonalBest.objects.filter(athlete__last_name=last, discipline__code=code):
        print("PB", last, p.athlete.birth_date, p.result, repr(p.implement), p.date, repr(p.source), p.competition[:50])
    for r in ProtocolResult.objects.filter(athlete__last_name=last, discipline__code=code).order_by("-date")[:8]:
        print("  R", last, r.date, r.result, repr(r.implement), r.competition[:50])
