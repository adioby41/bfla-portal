# Пятерной прыжок: код FieldLynx LJ1 (как у длины) — без него в lynx.evt стояла «1» и FieldLynx не брал протокол
# (Дима 21.12.2026, Рождественские старты).
from django.db import transaction

from apps.competitions.models import Competition, Discipline
from apps.protocols.services import start_lists

DRY = True
with transaction.atomic():
    d = Discipline.objects.get(code="five-jump")
    print("было:", repr(d.lynx_code))
    d.lynx_code = "LJ1"
    d.save(update_fields=["lynx_code"])
    text = start_lists.competition_evt(Competition.objects.get(pk=27), kind="field")
    print("\n".join(l for l in text.splitlines() if "Пятерной" in l))
    if DRY:
        transaction.set_rollback(True)
        print("ПРОБНЫЙ ПРОГОН: ничего не записано")
