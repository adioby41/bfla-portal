# Только чтение: разряды турнира Карбышева (№6) на портале для сверки с протоколом и ЕСК 2026.
from apps.competitions.models import Competition
from apps.protocols.models import HeatEntry
from apps.protocols.services.results_apply import is_belarusian
from apps.scoring.services import ranks

DRY = True

c = Competition.objects.get(pk=6)
print("COMP", c.pk, c.name, c.start_date, c.is_indoor)
for e in c.events.select_related("discipline", "age_group").order_by("pk"):
    d = e.discipline
    key = ranks.event_key(d.code, d.group, d.distance_m, getattr(d, "short_track", False))
    print("EVENT", e.pk, e.age_group.category, e.sex, d.code, d.group, d.distance_m, key, "|", d.name, "|",
          repr(getattr(e, "implement", "")), "| official", e.results_official_at)
    for i in HeatEntry.objects.filter(heat__event=e).select_related("athlete", "entry_row", "heat").order_by("heat__round", "heat__number", "position"):
        a = i.athlete
        now = "" if (i.status or not is_belarusian(a)) else ranks.rank_for(key, e.sex, e.age_group.category, i.result_value, c.start_date)
        print("R|" + "|".join(str(x) for x in (
            e.pk, i.heat.round, i.heat.number, getattr(i.entry_row, "bib", "") or "", a.last_name, a.first_name,
            a.birth_date, i.place, i.result, i.result_value, i.status, i.wind, i.rank, now, is_belarusian(a), i.is_relay)))
