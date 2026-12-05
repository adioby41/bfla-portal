# Турнир Карбышева (№6): финалы 60 м с/б девушек 05.12.2026 по фото стартовых протоколов (дорожка: номер).
from datetime import datetime
from zoneinfo import ZoneInfo

from django.db import transaction

from apps.entries.models import EntryRow
from apps.entries.services import open_start
from apps.protocols.models import Heat, HeatEntry

DRY = True
TZ = ZoneInfo("Europe/Minsk")
FINALS = {
    ("U16", "F"): ("11:35", {1: 293, 2: 339, 3: "Кольцова", 4: 458, 5: 96, 6: 217, 7: 8, 8: 562}),
    ("U18", "F"): ("11:30", {1: 288, 2: 513, 3: 16, 4: 373, 5: 478, 6: 374, 7: 391, 8: 627}),
}

with transaction.atomic():
    for (cat, sex), (time, lanes) in FINALS.items():
        from apps.competitions.models import CompetitionEvent
        event = CompetitionEvent.objects.get(competition_id=6, discipline__code="hurdles-60", sex=sex,
                                             age_group__category=cat)
        print("\n==", event.pk, cat, sex, "multi", event.multi_round,
              "круги", sorted(set(event.heats.values_list("round", flat=True))))
        final = Heat.objects.filter(event=event, round=Heat.Round.FINAL).first()
        if final is not None:
            have = list(final.entries.select_related("entry_row", "athlete").order_by("position"))
            print("  финал уже есть:", [(i.position, i.entry_row.bib, i.athlete.last_name, i.result) for i in have])
            assert not any(i.result or i.status for i in have), "в финале уже результаты"
            for i in have:
                if lanes.get(i.position) not in (i.entry_row.bib, i.athlete.last_name):
                    i.delete()
        for lane, bib in lanes.items():
            if isinstance(bib, str):   # в протоколе финала №687, в забегах у неё другой номер
                row = EntryRow.objects.filter(event=event, athlete__last_name=bib).select_related("athlete").first()
            else:
                row = EntryRow.objects.filter(event=event, bib=bib).select_related("athlete").first()
            assert row is not None, f"№{bib} нет в виде {cat} {sex}"
            open_start.place_in_heat(event, row, heat=1, lane=lane, round_no=Heat.Round.FINAL)
        final = Heat.objects.get(event=event, round=Heat.Round.FINAL, number=1)
        h, m = map(int, time.split(":"))
        final.start_at = datetime(2026, 12, 5, h, m, tzinfo=TZ)
        final.save(update_fields=["start_at"])
        for i in final.entries.select_related("entry_row", "athlete").order_by("position"):
            heat_i = HeatEntry.objects.filter(entry_row=i.entry_row, heat__round=Heat.Round.HEATS).first()
            print(f"  {i.position} №{i.entry_row.bib} {i.athlete.full_name} забег: {heat_i.result if heat_i else '-'}")
        print("  начало", final.start_at.astimezone(TZ))
    if DRY:
        transaction.set_rollback(True)
        print("ПРОБНЫЙ ПРОГОН")
