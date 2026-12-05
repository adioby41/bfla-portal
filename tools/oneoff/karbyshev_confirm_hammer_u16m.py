# Карбышев (№6): утвердить молот юноши U16 (05.12.2026), как кнопка «Утвердить». Порайко оставлен NM (Дима).
from django.db import transaction
from django.utils import timezone

from apps.athletes.services import portal_results
from apps.competitions.models import CompetitionEvent
from apps.protocols.models import HeatEntry
from apps.protocols.services import advance, results_apply

DRY = True

with transaction.atomic():
    e = CompetitionEvent.objects.get(competition_id=6, discipline__code="hammer", sex="M", age_group__category="U16")
    last = advance.last_round(e)
    if last is not None:
        print("DNS добавлено", results_apply.mark_absent(e, last))
    e.results_official_at = timezone.now()
    e.official_round = last
    e.save(update_fields=["results_official_at", "official_round"])
    print("after", advance.after_confirm(e))
    portal_results.sync_event_safely(e)
    for i in HeatEntry.objects.filter(heat__event=e).select_related("athlete").order_by("place", "position"):
        print("I", i.place, i.athlete.full_name, i.status, i.result)
    print("УТВЕРЖДЕНО", e.results_official_at)
    if DRY:
        transaction.set_rollback(True)
        print("ПРОБНЫЙ ПРОГОН")
