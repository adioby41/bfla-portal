# «Рождественские старты» (№27): кнопка «Стартовые протоколы» (Lynx) серая — final_ready ложно.
# Плюс приём Lynx (в эфире) и номера видов для lynx.evt. Показываем заявки соревнования и ставим «окончательная сформирована» тем, у кого её нет (Дима 21.12.2026).
from django.db import transaction
from django.utils import timezone

from apps.competitions.models import Competition

DRY = True
c = Competition.objects.get(pk=27)
for e in c.entries.select_related("organization"):
    print("ЗАЯВКА", e.pk, e.organization.name, e.status, "final_at", e.final_at, "строк", e.rows.count())
print("final_ready было:", c.final_ready(), "| lynx_live", c.lynx_live, "| ключ Сборщика", bool(c.lynx_key_hash))
with transaction.atomic():
    from apps.entries.models import Entry
    now = timezone.now()
    for e in c.entries.exclude(status__in=[Entry.Status.DRAFT, Entry.Status.WITHDRAWN, Entry.Status.REJECTED]).filter(final_at__isnull=True):
        e.final_at = now
        e.save(update_fields=["final_at"])
        print("  поставлено final_at", e.pk)
    c.lynx_live = True                       # Дима: «включи приём lynx»
    c.save(update_fields=["lynx_live"])
    from apps.protocols.services import start_lists
    print("номера видов Lynx до:", list(c.events.values_list("lynx_number", flat=True)))
    start_lists.number_events(c)
    print("номера видов Lynx после:", list(c.events.order_by("start_at").values_list("lynx_number", flat=True)))
    c = Competition.objects.get(pk=27)
    print("final_ready стало:", c.final_ready(), "| lynx_live", c.lynx_live)
    print(start_lists.competition_evt(c, kind="track")[:600])
    if DRY:
        transaction.set_rollback(True)
        print("ПРОБНЫЙ ПРОГОН: ничего не записано")
