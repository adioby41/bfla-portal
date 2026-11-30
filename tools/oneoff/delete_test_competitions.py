# Удаление тестовых соревнований.
# Запуск через Actions → «Разовый скрипт на сервере» (oneoff.yml).
#
# Пробный прогон (DRY = True): печатает все соревнования, отмечает кандидатов в тестовые
# (флажок «тестовое» или «тест/test/проверка/пробн» в названии) и показывает,
# что удалится вместе с каждым из DELETE_IDS. Транзакция откатывается.
# Запись (DRY = False): удаляет только соревнования из DELETE_IDS.
import re
from collections import Counter

from django.db import router, transaction
from django.db.models.deletion import Collector

from apps.competitions.models import Competition

DRY = True

# id соревнований, подтверждённых к удалению
DELETE_IDS = [10, 13, 11]

TEST_RE = re.compile(r"тест|test|проверк|пробн|демо|demo|черновик", re.I)


class Rollback(Exception):
    pass


def what_cascades(obj):
    c = Collector(using=router.db_for_write(type(obj)))
    c.collect([obj])
    cnt = Counter()
    for model, objs in c.data.items():
        cnt[model._meta.label] += len(objs)
    for qs in c.fast_deletes:
        n = qs.count()
        if n:
            cnt[qs.model._meta.label] += n
    return cnt


print("=== Все соревнования ===")
for c in Competition.objects.order_by("start_date", "id"):
    mark = "КАНДИДАТ" if (c.is_test or TEST_RE.search(c.name or "")) else ""
    print(f"{c.id:>5} | {c.start_date} | test={'да' if c.is_test else 'нет'} | "
          f"опубл={'да' if c.published else 'нет'} | {c.city} | {c.name} | {mark}")

print()
print("=== Кандидаты ===")
cands = [c for c in Competition.objects.order_by("start_date", "id")
         if c.is_test or TEST_RE.search(c.name or "")]
for c in cands:
    cnt = what_cascades(c)
    print(f"{c.id}: {c.name} ({c.start_date}, {c.city}), test={c.is_test}")
    for k, v in sorted(cnt.items()):
        print(f"      {k}: {v}")
print("Кандидатов:", len(cands))

if DELETE_IDS:
    print()
    print(f"=== Удаление {DELETE_IDS} (DRY={DRY}) ===")
    try:
        with transaction.atomic():
            found = list(Competition.objects.filter(id__in=DELETE_IDS))
            missing = set(DELETE_IDS) - {c.id for c in found}
            if missing:
                print("Не найдены:", sorted(missing))
            for c in found:
                cid = c.id
                try:
                    with transaction.atomic():
                        n, per = c.delete()
                    print(f"Удалено {cid} «{c.name}»: {n} объектов {dict(per)}")
                except Exception as e:
                    print(f"НЕ удалено {cid} «{c.name}»: {type(e).__name__}: {e}")
            if DRY:
                raise Rollback
    except Rollback:
        print("Пробный прогон: изменения откачены")
    print("Осталось соревнований:", Competition.objects.count())
