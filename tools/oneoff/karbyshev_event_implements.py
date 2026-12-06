# Турнир Карбышева (№6): вес снаряда у видов 2 гр. (U16), где по положению он не как обычно у группы.
# Положение: юноши 2 гр. копьё 600 г, диск 1,5 кг; девушки 2 гр. диск 1 кг. Запускать после выкладки PR #120 (поле implement).
from django.db import transaction

from apps.competitions.models import CompetitionEvent

DRY = True
WANT = {("javelin", "M"): "600 г", ("discus", "M"): "1,5 кг", ("discus", "F"): "1 кг"}
with transaction.atomic():
    for ev in CompetitionEvent.objects.filter(competition_id=6, age_group__category="U16").select_related("discipline"):
        w = WANT.get((ev.discipline.code, ev.sex))
        if w:
            print("SET", ev.pk, ev.discipline.code, ev.sex, repr(ev.implement), "→", w)
            ev.implement = w
            ev.save(update_fields=["implement"])
    if DRY:
        transaction.set_rollback(True)
        print("DRY: откат")
