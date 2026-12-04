# Турнир Карбышева (№6): финалы 60 м 04.12.2026 по фото стартовых протоколов (дорожка: номер).
from datetime import datetime
from zoneinfo import ZoneInfo

from django.db import transaction

from apps.entries.models import EntryRow
from apps.entries.services import open_start
from apps.protocols.models import Heat, HeatEntry

DRY = True
TZ = ZoneInfo("Europe/Minsk")
FINALS = {  # (группа, пол): (начало, {дорожка: номер})
    ("U16", "M"): ("14:00", {1: 181, 2: 334, 3: 630, 4: 325, 5: 326, 6: 634, 7: 368, 8: 191}),
    ("U18", "M"): ("13:55", {1: 419, 2: 417, 3: 550, 4: 535, 5: 561, 6: 416, 7: 227, 8: 228}),
    ("U16", "F"): ("13:50", {1: 217, 2: 439, 3: 631, 4: 283, 5: 203, 6: 457, 7: 267, 8: 409}),
    ("U18", "F"): ("13:05", {1: 624, 2: 621, 3: 401, 4: 17, 5: 623, 6: 480, 7: 461, 8: 97}),
}

with transaction.atomic():
    for (cat, sex), (time, lanes) in FINALS.items():
        from apps.competitions.models import CompetitionEvent
        event = CompetitionEvent.objects.get(competition_id=6, discipline__code="run-60", sex=sex,
                                             age_group__category=cat)
        print("\n==", event.pk, cat, sex, "multi", event.multi_round,
              "круги", sorted(set(event.heats.values_list("round", flat=True))))
        final = Heat.objects.filter(event=event, round=Heat.Round.FINAL).first()
        if final is not None:
            have = list(final.entries.select_related("entry_row", "athlete").order_by("position"))
            print("  финал уже есть:", [(i.position, i.entry_row.bib, i.athlete.last_name, i.result) for i in have])
            assert not any(i.result or i.status for i in have), "в финале уже результаты"
            for i in have:
                if lanes.get(i.position) != i.entry_row.bib:
                    i.delete()
        for lane, bib in lanes.items():
            row = EntryRow.objects.filter(event=event, bib=bib).select_related("athlete").first()
            assert row is not None, f"№{bib} нет в виде {cat} {sex}"
            open_start.place_in_heat(event, row, heat=1, lane=lane, round_no=Heat.Round.FINAL)
        final = Heat.objects.get(event=event, round=Heat.Round.FINAL, number=1)
        h, m = map(int, time.split(":"))
        final.start_at = datetime(2026, 12, 4, h, m, tzinfo=TZ)
        final.save(update_fields=["start_at"])
        for i in final.entries.select_related("entry_row", "athlete").order_by("position"):
            heat_i = HeatEntry.objects.filter(entry_row=i.entry_row, heat__round=Heat.Round.HEATS).first()
            print(f"  {i.position} №{i.entry_row.bib} {i.athlete.full_name} забег: {heat_i.result if heat_i else '-'}")
        print("  начало", final.start_at.astimezone(TZ))
    if DRY:
        transaction.set_rollback(True)
        print("ПРОБНЫЙ ПРОГОН")
