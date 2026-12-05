# Карбышев (№6): утвердить результаты всех видов 1 дня (04.12.2026), как кнопка «Утвердить» у секретаря.
# Решение Димы 05.12.2026: результаты и места как на портале.
from django.db import transaction
from django.utils import timezone

from apps.competitions.models import Competition
from apps.protocols.models import HeatEntry
from apps.protocols.services import advance, results_apply

DRY = True


def snapshot(event):
    return {i.pk: (i.place, i.status, i.result) for i in HeatEntry.objects.filter(heat__event=event)}


c = Competition.objects.get(pk=6)
done = 0
with transaction.atomic():
    for e in c.events.select_related("discipline", "age_group").order_by("start_at"):
        if not e.start_at or timezone.localtime(e.start_at).date().isoformat() != "2026-12-04":
            continue
        before = snapshot(e)
        last = advance.last_round(e)
        absent = results_apply.mark_absent(e, last) if last is not None else 0
        e.results_official_at = timezone.now()
        e.official_round = last
        e.save(update_fields=["results_official_at", "official_round"])
        text = advance.after_confirm(e)
        after = snapshot(e)
        changed = [(pk, before[pk], after.get(pk)) for pk in before if before[pk] != after.get(pk)]
        done += 1
        print("OK", e.pk, e.age_group.category, e.sex, e.discipline.code, "круг", last, "DNS добавлено", absent,
              "изменений", len(changed), text)
        for ch in changed:
            print("   CHANGED", ch)
    print("УТВЕРЖДЕНО ВИДОВ", done)
    if DRY:
        transaction.set_rollback(True)
        print("ПРОБНЫЙ ПРОГОН, откат")
