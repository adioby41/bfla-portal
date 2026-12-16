# «Рождественские старты» (№27): подъём высот из регламента (п. 7) в виды высота и шест (Дима 16.12.2026).
# «Далее по 2/5 см» без верхней границы: три высоты сверх, дальше секретарь добавит сам.
from django.db import transaction

from apps.competitions.models import Competition

DRY = True
HEIGHTS = {
    ("high-jump", "M"): "1.80 1.85 1.90 1.95 2.00 2.05 2.10 2.14 2.18 2.22 2.26 2.28 2.30 2.32",
    ("high-jump", "F"): "1.55 1.60 1.65 1.70 1.73 1.76 1.79 1.82 1.85 1.88 1.91 1.93 1.95 1.97",
    ("pole-vault", "M"): "4.30 4.50 4.70 4.90 5.10 5.30 5.50 5.60 5.70 5.75 5.80 5.85",
    ("pole-vault", "F"): "3.20 3.40 3.60 3.80 4.00 4.15 4.30 4.35 4.40 4.45",
}
c = Competition.objects.get(pk=27)
with transaction.atomic():
    for ev in c.events.filter(discipline__group="jump_v").select_related("discipline"):
        new = HEIGHTS[(ev.discipline.code, ev.sex)]
        print(ev.pk, ev.discipline.code, ev.sex, "|", ev.bar_heights or "-", "→", new)
        ev.bar_heights = new
        ev.save(update_fields=["bar_heights"])
    if DRY:
        transaction.set_rollback(True)
        print("ПРОБНЫЙ ПРОГОН: ничего не записано")
