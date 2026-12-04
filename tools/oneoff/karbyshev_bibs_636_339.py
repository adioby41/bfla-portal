# Турнир Карбышева (№6): Кравчук Арсений получает №636, Якутенко Мария №339 (решение Димы 04.12.2026);
# Кравчук ставится в 60 м с/б юноши U18, забег 2, дорожка 1.
from django.db import transaction

from apps.competitions.models import CompetitionEvent
from apps.entries.models import EntryRow
from apps.entries.services import open_start

DRY = True

with transaction.atomic():
    rows = EntryRow.objects.filter(entry__competition_id=6, bib__in=[339, 636]).select_related("athlete", "event__discipline")
    for r in rows:
        print("ДО", r.bib, r.athlete.full_name, r.event.discipline.code, r.event.sex)
    kr = {r.athlete_id for r in rows if r.athlete.last_name == "Кравчук"}
    ya = {r.athlete_id for r in rows if r.athlete.last_name == "Якутенко"}
    assert len(kr) == 1 and len(ya) == 1, (kr, ya)
    EntryRow.objects.filter(entry__competition_id=6, athlete_id__in=ya).update(bib=None)
    EntryRow.objects.filter(entry__competition_id=6, athlete_id__in=kr).update(bib=636)
    EntryRow.objects.filter(entry__competition_id=6, athlete_id__in=ya).update(bib=339)
    event = CompetitionEvent.objects.get(competition_id=6, discipline__code="hurdles-60", sex="M", age_group__category="U18")
    athlete = EntryRow.objects.filter(athlete_id__in=kr).first().athlete
    open_start.add_participant(event, athlete, bib=636, heat=2, lane=1, round_no=open_start.default_round(event))
    for r in EntryRow.objects.filter(entry__competition_id=6, bib__in=[339, 636]).select_related("athlete", "event__discipline"):
        print("ПОСЛЕ", r.bib, r.athlete.full_name, r.event.discipline.code, r.event.sex)
    h = event.heats.get(round=open_start.default_round(event), number=2)
    print("60 с/б забег 2:", [(i.position, i.entry_row.bib, i.athlete.last_name) for i in h.entries.order_by("position")])
    if DRY:
        transaction.set_rollback(True)
        print("ПРОБНЫЙ ПРОГОН")
