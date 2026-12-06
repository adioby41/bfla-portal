# Карбышев (№6), 06.12.2026: утвердить все ещё не утверждённые виды по команде Димы («загружай»),
# после правок по итоговому протоколу. Результаты уходят в карточки спортсменов (portal_results).
from decimal import Decimal

from django.db import transaction
from django.utils import timezone

from apps.athletes.services import portal_results
from apps.competitions.models import CompetitionEvent
from apps.protocols.models import HeatEntry
from apps.protocols.services import advance, results_apply

DRY = True
with transaction.atomic():
    for bib in (191, 259):
        i = HeatEntry.objects.select_related("athlete").get(heat__event__competition_id=6, heat__event__discipline__code="run-300-sh",
                                                           heat__event__age_group__category="U16", heat__event__sex="M", entry_row__bib=bib)
        print("TIE", bib, i.athlete.full_name, i.result_value, i.result, i.place, i.thousandths)
        if i.result_value == Decimal("39.840") and i.place == 6:
            i.place = 5          # одинаковое время без тысячных: делят 5-е место (как в протоколе)
            i.save(update_fields=["place"])
    qs = CompetitionEvent.objects.filter(competition_id=6, results_official_at__isnull=True).select_related("discipline", "age_group")
    for e in qs.order_by("pk"):
        last = advance.last_round(e)
        absent = results_apply.mark_absent(e, last) if last is not None else 0
        e.results_official_at = timezone.now()
        e.official_round = last
        e.save(update_fields=["results_official_at", "official_round"])
        advance.after_confirm(e)
        portal_results.sync_event_safely(e)
        n = HeatEntry.objects.filter(heat__event=e, heat__round=last).count()
        print("OK", e.pk, e.discipline.code, e.sex, e.age_group.category, "круг", last, "участников", n, "DNS добавлено", absent)
    if DRY:
        transaction.set_rollback(True)
        print("ПРОБНЫЙ ПРОГОН")
