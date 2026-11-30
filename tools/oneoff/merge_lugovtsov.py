# Объединение дублей спортсменов: Луговцов Александр: три карточки в 24459 (решение 30.11.2026).
# Запуск: ... exec -T web python manage.py shell < merge_dubli_srednyaya.py
# DRY = True  — пробный прогон: всё делается в транзакции и откатывается, база не меняется.
# DRY = False — запись. Перед этим бэкап pg_dump.
DRY = True

from datetime import datetime

from django.db import transaction

from apps.athletes.models import Athlete
from apps.athletes.services.merge import MergeError, merge
from apps.athletes.services.protocol_results import rebuild_bests
from apps.athletes.services.wa_points import update_main_disciplines

# оставляемая карточка (id, фамилия, имя, дата), убираемая карточка (id, фамилия, имя, дата)
PAIRS = [
    [24459, "Луговцов", "Александр", "28.08.2009", 47298, "Луговцов", "Александр", "28.08.2013"],
    [24459, "Луговцов", "Александр", "28.08.2009", 26410, "Луговцов", "Александр", "27.08.2015"],
]


class Rollback(Exception):
    pass


def norm(s):
    return (s or "").lower().replace("ё", "е").strip()


def same(a, last, first, date):
    """Карточка всё ещё та, что была в файле (фамилию/имя/дату никто не менял)."""
    return (norm(a.last_name), norm(a.first_name), a.birth_date) == (
        norm(last), norm(first), datetime.strptime(date, "%d.%m.%Y").date())


done, skipped, keeps = [], [], set()
try:
    with transaction.atomic():
        for row, (kid, kl, kf, kd, oid, ol, of, od) in enumerate(PAIRS, 1):
            k, o = Athlete.objects.filter(pk=kid).first(), Athlete.objects.filter(pk=oid).first()
            if k is None or o is None:
                skipped.append((row, kid, oid, "карточки уже нет: " + ("%d" % kid if k is None else "%d" % oid)))
                continue
            if not same(k, kl, kf, kd) or not same(o, ol, of, od):
                skipped.append((row, kid, oid, "карточку меняли после выгрузки: %s %s %s / %s %s %s" % (
                    k.last_name, k.first_name, k.birth_date, o.last_name, o.first_name, o.birth_date)))
                continue
            rk, ro = k.protocol_results.count(), o.protocol_results.count()
            try:
                with transaction.atomic():
                    merge(k, o, typo=True)
            except MergeError as e:
                skipped.append((row, kid, oid, str(e)))
                continue
            keeps.add(kid)
            done.append((row, kid, oid, rk, ro, k.protocol_results.count()))
        print("Объединено:", len(done), "| пропущено:", len(skipped))
        for row, kid, oid, rk, ro, rn in done:
            print("  №%d  %d <- %d  результатов %d + %d = %d" % (row, kid, oid, rk, ro, rn))
        for row, kid, oid, why in skipped:
            print("  ПРОПУСК №%d  %d <- %d: %s" % (row, kid, oid, why))
        if keeps:
            print("ЛР/СБ:", dict(rebuild_bests(sorted(keeps))))
            print("Основные виды:", update_main_disciplines(Athlete.objects.filter(pk__in=keeps)))
        if DRY:
            raise Rollback
except Rollback:
    print("ПРОБНЫЙ ПРОГОН: изменения откачены, база не тронута.")
else:
    print("ЗАПИСАНО.")
