# Карбышев (№6), молот юноши U16, 05.12.2026: правки по итоговому протоколу (фото Димы).
# Анисковец Александр (id 17842) добавлен: x, 60.85, x, 62.10, x, 63.47 (№186 в соревновании занят Анисковец Ангелиной,
# поэтому номер не ставим). Таравский: x, r → NM (было DNS). Утверждение отдельно.
from django.db import transaction

from apps.athletes.models import Athlete
from apps.competitions.models import CompetitionEvent
from apps.entries.services import open_start
from apps.protocols.models import HeatEntry
from apps.protocols.services import results_apply

DRY = True
A = lambda *ms: [{"m": m, "w": ""} for m in ms] + [{"m": "", "w": ""}] * (6 - len(ms))

with transaction.atomic():
    e = CompetitionEvent.objects.get(competition_id=6, discipline__code="hammer", sex="M", age_group__category="U16")
    rnd = e.heats.values_list("round", flat=True).first()
    a = Athlete.objects.get(pk=17842)
    row = open_start.add_participant(e, a, team="Брестский, ДЮСШ Прибужье", heat=1, lane=5, round_no=rnd)
    item = HeatEntry.objects.get(heat__event=e, entry_row=row)
    item.attempts = A("X", "60.85", "X", "62.10", "X", "63.47")
    item.save(update_fields=["attempts"])
    t = HeatEntry.objects.get(heat__event=e, entry_row__bib=602)
    t.status = "NM"
    t.attempts = A("X", "r")
    t.save(update_fields=["status", "attempts"])
    results_apply.recompute_event(e)
    for i in HeatEntry.objects.filter(heat__event=e).select_related("entry_row", "athlete").order_by("place", "position"):
        print("I", i.place, i.entry_row.bib, i.athlete.full_name, i.status, i.result, i.rank)
    if DRY:
        transaction.set_rollback(True)
        print("ПРОБНЫЙ ПРОГОН")
