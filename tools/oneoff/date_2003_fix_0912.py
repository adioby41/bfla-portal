"""Перезагрузка 09.12: 11 строк «Открытый кубок г. Минска … 2023» записаны датой 2003-06-20 (опечатка в шапке протокола).
Дата -> 2023-06-20, ЛР/СБ, затем витрина аналитики (падала на возрасте < 0). DRY = True: только печать."""
DRY = True
from datetime import date

from django.db import transaction

from apps.athletes.models import ProtocolResult
from apps.athletes.services import protocol_results as pr

SRC = "2023__июнь__Открытый кубок г. Минска и первенство среди юниоров (окончательный).pdf"
with transaction.atomic():
    qs = ProtocolResult.objects.filter(source=SRC, date__year=2003)
    print("строк с 2003:", qs.count(), "остальные даты файла:", sorted(set(ProtocolResult.objects.filter(source=SRC)
          .exclude(date__year=2003).values_list("date", flat=True))))
    ids = set(qs.values_list("athlete_id", flat=True))
    moved = dup = 0
    for r in qs:
        if ProtocolResult.objects.filter(athlete_id=r.athlete_id, discipline_id=r.discipline_id, date=date(2023, 6, 20),
                                         result=r.result, round=r.round).exists():
            r.delete(); dup += 1
        else:
            r.date = date(2023, 6, 20); r.save(update_fields=["date"]); moved += 1
    print("дата исправлена", moved, "дублей убрано", dup)
    print("ЛР/СБ:", dict(pr.rebuild_bests(ids)))
    from apps.analytics.mart import build as mart_build
    print("витрина аналитики:", mart_build())
    if DRY:
        transaction.set_rollback(True); print("DRY: ничего не записано")
    else:
        print("ЗАПИСАНО")
