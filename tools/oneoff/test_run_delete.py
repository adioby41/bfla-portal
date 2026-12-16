# Удалить тестовое соревнование прогона (№41) и его вымышленных участников без карточки (Дима, 16.12.2026).
from collections import Counter

from django.db import transaction

from apps.athletes.models import Athlete
from apps.competitions.models import Competition
from apps.entries.models import EntryRow

DRY = True

PK = 41
c = Competition.objects.get(pk=PK)
assert c.is_test and c.name.startswith("ТЕСТ. Прогон Lynx"), (c.pk, c.name, c.is_test)
guest_ids = set(EntryRow.objects.filter(entry__competition=c, athlete__status=Athlete.Status.GUEST)
                .values_list("athlete_id", flat=True))
other = set(EntryRow.objects.filter(athlete_id__in=guest_ids).exclude(entry__competition=c)
            .values_list("athlete_id", flat=True))
real = EntryRow.objects.filter(entry__competition=c).exclude(athlete__status=Athlete.Status.GUEST).count()
print("соревнование", c.pk, c.name, "| участников без карточки", len(guest_ids), "| из них есть старты где-то ещё",
      len(other), "| спортсменов базы в нём", real)
files = []
for rel in ("live_runs", "live_attempts"):
    for obj in getattr(c, rel).exclude(photo="").exclude(photo__isnull=True):
        files.append(obj.photo.name)
print("снимков у забегов и попыток:", len(files), files[:10])

with transaction.atomic():
    deleted, by_model = c.delete()
    print("удалено вместе с соревнованием:", deleted, dict(Counter(by_model)))
    gone = Athlete.objects.filter(pk__in=guest_ids - other, status=Athlete.Status.GUEST)
    names = list(gone.values_list("last_name", "first_name"))
    n, _ = gone.delete()
    print("удалено участников без карточки:", n, names)
    print("соревнование", PK, "осталось:", Competition.objects.filter(pk=PK).exists())
    if DRY:
        transaction.set_rollback(True)
        print("ПРОБНЫЙ ПРОГОН: ничего не удалено")
    else:
        from django.core.files.storage import default_storage
        for name in files:
            default_storage.delete(name)
        print("файлы снимков удалены:", len(files))
