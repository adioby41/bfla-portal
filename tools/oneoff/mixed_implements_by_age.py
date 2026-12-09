# Смешанные виды со снарядами (Дима, 09.12.2026, «Разобрать по возрасту»): в виде одного соревнования остались
# разные снаряды (после merge_implements 07.12 — 674 вида, несколько групп в одной таблице). Каждому спортсмену —
# снаряд его возрастной группы по нормам (пометка «вес (старшая группа)»). Вес из заголовка вида не трогаем,
# ветеранов 35+ тоже. Затем ЛР/СБ затронутых спортсменов заново. DRY = True — только показать.
import re
from collections import Counter, defaultdict

from django.db import transaction

from apps.athletes.models import PersonalBest, ProtocolResult, SeasonBest
from apps.athletes.services.protocol_results import (ADULT_KG, _parse_kg, implement_note, rebuild_bests,
                                                     section_weight)

DRY = True
THROWS = r"^(shot-put|discus|javelin|hammer|hurdles|steeple)"


def phys(code: str, sex: str, note: str) -> str:
    if not note:
        return "взрослый"
    kg = _parse_kg(note)
    if kg is not None:
        return f"{kg:g} кг"
    cm = re.search(r"(\d+(?:,\d+)?)\s*см", note)
    return cm[1] + " см" if cm else note.replace("барьеры ", "")


rows = list(ProtocolResult.objects.filter(discipline__code__regex=THROWS).select_related("discipline", "athlete")
            .only("pk", "athlete_id", "athlete__sex", "athlete__birth_date", "athlete__last_name",
                  "athlete__first_name", "discipline__code", "competition", "source", "event_label", "implement",
                  "date", "result"))
groups = defaultdict(list)
for r in rows:
    groups[(r.competition, r.source, r.discipline.code, r.athlete.sex, r.event_label)].append(r)

stats, kinds, changed = Counter(), Counter(), []
for key, items in groups.items():
    comp, src, code, sex, label = key
    if len({phys(code, sex, r.implement) for r in items}) < 2:
        continue
    stats["смешанных видов"] += 1
    if section_weight(label):
        stats["вес в заголовке: не трогаем (видов)"] += 1
        continue
    for r in items:
        b = r.athlete.birth_date
        if not b:
            stats["нет даты рождения"] += 1
            continue
        if r.date.year - b.year >= 35:
            stats["ветераны 35+"] += 1
            continue
        new = implement_note(code, sex, b, r.date)
        if new == r.implement:
            continue
        kinds[(code.removesuffix("-sh"), sex, r.implement or "взрослый", new or "взрослый")] += 1
        if r.date.year >= 2025 and stats["примеры"] < 60:
            stats["примеры"] += 1
            print("CHG", r.date, "|", comp[:55], "|", code, sex, "|", label[:45], "|", r.athlete, b, r.result,
                  repr(r.implement), "→", repr(new))
        r.implement = new
        changed.append(r)
    after = {phys(code, sex, r.implement) for r in items}
    stats["после: виды всё ещё с разными снарядами (разные группы)"] += len(after) > 1
ids = {r.athlete_id for r in changed}
for k, v in sorted(stats.items()):
    print("STAT", k, v)
for k, v in kinds.most_common():
    print("KIND", v, k)
print("STAT результатов меняется", len(changed), "спортсменов", len(ids))

with transaction.atomic():
    ProtocolResult.objects.bulk_update(changed, ["implement"], batch_size=2000)
    PersonalBest.objects.filter(athlete_id__in=ids, source="").delete()
    SeasonBest.objects.filter(athlete_id__in=ids, source="").delete()
    print("REBUILD", dict(rebuild_bests(ids)))
    if not DRY:
        from apps.analytics import mart
        print("MART", mart.build())
    if DRY:
        transaction.set_rollback(True)
        print("DRY: откат")
