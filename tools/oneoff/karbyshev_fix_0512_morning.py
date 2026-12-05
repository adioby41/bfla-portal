# Турнир Карбышева (№6), 05.12.2026 утро, по просьбе Димы:
# 1000 м девушки U18: Свистун №526 из забега 1 в забег 2 (№10), в забеге 1 порядок как на фото.
# 300 м юноши U16: Литвинюк Кирилл №25 убран из стартового (в обновлённом файле его нет).
from django.db import transaction

from apps.competitions.models import CompetitionEvent
from apps.entries.services import open_start
from apps.protocols.models import HeatEntry

DRY = True

with transaction.atomic():
    e = CompetitionEvent.objects.get(competition_id=6, discipline__code="run-1000-sh", sex="F", age_group__category="U18")
    rnd = open_start.default_round(e)
    sv = HeatEntry.objects.get(heat__event=e, entry_row__bib=526)
    assert not (sv.result or sv.status)
    open_start.place_in_heat(e, sv.entry_row, heat=2, lane=10, round_no=rnd)
    for pos, bib in enumerate([465, 588, 406, 53, 52, 46, 393], 1):
        i = HeatEntry.objects.get(heat__event=e, entry_row__bib=bib)
        i.position = pos
        i.save(update_fields=["position"])
    for h in e.heats.all():
        print("1000 ж", h.label, [(i.position, i.entry_row.bib, i.athlete.last_name) for i in h.entries.order_by("position")])

    e = CompetitionEvent.objects.get(competition_id=6, discipline__code="run-300-sh", sex="M", age_group__category="U16")
    rows = [i.entry_row for i in HeatEntry.objects.filter(heat__event=e, entry_row__bib=25).select_related("entry_row", "athlete")]
    for r in rows:
        print("УБИРАЮ 300 м:", r.bib, r.athlete.full_name)
        open_start.remove_participant(r)
    if DRY:
        transaction.set_rollback(True)
        print("ПРОБНЫЙ ПРОГОН")
