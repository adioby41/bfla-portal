"""Собрать очередь «Правки» на экране «Люди портала» (похожие карточки людей). Ничего не объединяет.
DRY = True: посчитать и откатить."""

DRY = True

from collections import Counter

from django.db import transaction

from apps.people.models import PersonMatch
from apps.people.services.linking import live, queue_similar


class Rollback(Exception):
    pass


try:
    with transaction.atomic():
        added = 0
        for person in live().order_by("pk").iterator(chunk_size=500):
            added += queue_similar(person)
        reasons = Counter(PersonMatch.objects.filter(status="open").values_list("reason", flat=True))
        print(f"Новых пар: {added}, всего ждут решения: {sum(reasons.values())}")
        for r, n in reasons.most_common():
            print(f"  {r}: {n}")
        if DRY:
            raise Rollback
except Rollback:
    print("Пробный прогон: откатено")
else:
    print("Записано")
