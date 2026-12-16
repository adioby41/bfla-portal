# «Рождественские старты» (№27): убрать стартовые (забеги/секторы, созданные при внесении участников 16.12)
# и снять публикацию стартовых. Участники (строки заявки) остаются, стартовые сделает секретарь (Дима 16.12.2026).
from django.db import transaction

from apps.competitions.models import Competition
from apps.entries.models import EntryRow
from apps.protocols.models import Heat, HeatEntry

DRY = True
PK = 27

c = Competition.objects.get(pk=PK)
print("было: start_published_at", c.start_published_at, "| entries_public", c.entries_public, "| status", c.status())
items = HeatEntry.objects.filter(heat__event__competition=c)
assert not any(i.result_value is not None or i.status or i.attempts for i in items), "есть результаты"
with transaction.atomic():
    print("мест в забегах:", items.count(), "| забегов/потоков:", Heat.objects.filter(event__competition=c).count())
    items.delete()
    Heat.objects.filter(event__competition=c).delete()
    c.start_published_at = None
    c.save(update_fields=["start_published_at"])
    print("стало: забегов", Heat.objects.filter(event__competition=c).count(), "| участников",
          EntryRow.objects.filter(entry__competition=c).count(), "| start_published_at", c.start_published_at)
    if DRY:
        transaction.set_rollback(True)
        print("ПРОБНЫЙ ПРОГОН: ничего не записано")
