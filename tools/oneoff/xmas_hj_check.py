# Рождественские старты (№27): только чтение — высота М: результаты на портале (сверка с протоколом секретаря).
from apps.competitions.models import Competition
from apps.protocols.models import HeatEntry

DRY = True
c = Competition.objects.get(pk=27)
ev = c.events.get(discipline__name__icontains="высот", sex="M")
print("ВЫСОТА_BARS", ev.bar_heights)
for i in HeatEntry.objects.filter(heat__event=ev).select_related("entry_row", "athlete").order_by("place", "position"):
    print("HJ", i.athlete.last_name, i.athlete.first_name, "| bib", i.entry_row.bib, "| part", i.entry_row.scoring_part(), "| место", i.place, "| рез", i.result, "| статус", i.status, "| попытки", i.attempts)
