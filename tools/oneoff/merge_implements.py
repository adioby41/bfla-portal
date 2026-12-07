# Объединение снарядов в базе результатов (Дима, 07.12.2026). DRY = True — только показать.
# 1) Пометка снаряда — только вес/высота: «молот 4 кг (U16)» и «молот 4 кг (U18)» → «молот 4 кг» (результаты, ЛР, СБ).
# 2) Один вид одного соревнования — один снаряд:
#    вес в заголовке вида («(7,26кг)», «(700гр)») — у всех он; взрослая секция без веса — взрослый у всех;
#    иначе снаряд большинства, если у него не меньше 75 % участников вида. Остальные смешанные виды не трогаем — список.
# 3) ЛР и СБ затронутых спортсменов пересчитываются из протоколов (ЛР с WA и внесённые вручную остаются).
import re
from collections import Counter, defaultdict

from django.db import transaction

from apps.athletes.models import PersonalBest, ProtocolResult, SeasonBest
from apps.athletes.services.protocol_results import (ADULT_KG, THROW_NAMES, _kg_text, _parse_kg, adult_section,
                                                     rebuild_bests, section_weight)

DRY = True
THROWS = r"^(shot-put|discus|javelin|hammer|hurdles|steeple)"
GROUP_TAIL = re.compile(r"^(.*\d\s*(?:кг|г|см))\s*\(U\d\d\)$")
SHARE = 0.75


def short(note: str) -> str:
    m = GROUP_TAIL.match(note or "")
    return m[1] if m else (note or "")


def phys(code: str, sex: str, note: str) -> str:
    if not note:
        return "взрослый"
    kg = _parse_kg(note)
    if kg is not None:
        return f"{kg:g} кг"
    cm = re.search(r"(\d+(?:,\d+)?)\s*см", note)
    return cm[1] + " см" if cm else note.replace("барьеры ", "")


def weight_note(code: str, sex: str, weight: str) -> str | None:
    base = code.removesuffix("-sh")
    if base not in THROW_NAMES or (base, sex) not in ADULT_KG:
        return None
    kg = _parse_kg(weight)
    adult = ADULT_KG[(base, sex)]
    if kg is None or kg > adult + 0.001:
        return None
    return "" if kg >= adult - 0.001 else f"{THROW_NAMES[base]} {_kg_text(kg)}"


rows = list(ProtocolResult.objects.filter(discipline__code__regex=THROWS)
            .select_related("discipline", "athlete").only("pk", "athlete_id", "athlete__sex", "athlete__birth_date",
                                                          "discipline__code", "competition", "source", "event_label",
                                                          "implement", "date", "result"))
stats = Counter()
new = {}
for r in rows:
    new[r.pk] = short(r.implement)
    if new[r.pk] != r.implement:
        stats["1. пометка без группы"] += 1

groups = defaultdict(list)
for r in rows:
    groups[(r.competition, r.source, r.discipline.code, r.athlete.sex, r.event_label)].append(r)

review, kinds = [], Counter()
for key, items in groups.items():
    comp, src, code, sex, label = key
    c = Counter(phys(code, sex, new[r.pk]) for r in items)
    if len(c) < 2:
        continue
    stats["2. смешанных видов"] += 1
    wrong_sex = re.search(r"девуш|девоч|женщ|юниорк", label, re.I) if sex == "M" else re.search(r"юнош|мальч|мужч|юниор(?!к)", label, re.I)
    target = None if wrong_sex else weight_note(code, sex, section_weight(label))
    how = "вес в заголовке"
    if target is None and not wrong_sex and adult_section(label, comp):
        target, how = "", "взрослая секция"
    if target is None and not wrong_sex:
        top, n = c.most_common(1)[0]
        if n / len(items) >= SHARE:
            target = next(new[r.pk] for r in items if phys(code, sex, new[r.pk]) == top)
            how = "большинство"
    if target is None:
        review.append((items[0].date, comp, code, sex, label, dict(c)))
        stats["2. оставлено на проверку (видов)"] += 1
        continue
    kinds[how] += 1
    for r in items:
        if new[r.pk] != target:
            stats[f"2. меняется снаряд ({how})"] += 1
            if stats[f"2. меняется снаряд ({how})"] <= 15 or (r.date.year == 2026 and how != "большинство"):
                print("CHG", how, "|", r.date, comp[:55], "|", code, sex, "|", label[:50], "|", r.athlete, r.result,
                      repr(new[r.pk]), "→", repr(target))
            new[r.pk] = target

changed = [r for r in rows if new[r.pk] != r.implement]
for r in changed:
    r.implement = new[r.pk]
ids = {r.athlete_id for r in changed}
for k, v in sorted(stats.items()):
    print("STAT", k, v)
print("STAT виды по правилу", dict(kinds))
print("STAT результатов меняется", len(changed), "спортсменов", len(ids))
review.sort(key=lambda x: (x[0], x[1]))
print("REVIEW_TOTAL", len(review))
for x in review:
    print("REVIEW", x[0], "|", x[1][:60], "|", x[2], x[3], "|", x[4][:60], "|", x[5])

with transaction.atomic():
    ProtocolResult.objects.bulk_update(changed, ["implement"], batch_size=2000)
    pb_before = {(p.athlete_id, p.discipline_id, p.implement): p.result
                 for p in PersonalBest.objects.filter(athlete_id__in=ids)}
    PersonalBest.objects.filter(athlete_id__in=ids, source="").delete()
    SeasonBest.objects.filter(athlete_id__in=ids, source="").delete()
    print("REBUILD", dict(rebuild_bests(ids)))
    # пометки у ЛР/СБ с WA и внесённых вручную — тоже без группы
    for model in (PersonalBest, SeasonBest):
        fix = [b for b in model.objects.filter(implement__regex=r"\(U\d\d\)$") if short(b.implement) != b.implement]
        for b in fix:
            b.implement = short(b.implement)
        model.objects.bulk_update(fix, ["implement"], batch_size=2000)
        print("LABELS", model.__name__, len(fix))
    left = (ProtocolResult.objects.filter(implement__regex=r"\d\s*(кг|г|см)\s*\(U\d\d\)$").count(),
            PersonalBest.objects.filter(implement__regex=r"\d\s*(кг|г|см)\s*\(U\d\d\)$").count())
    print("LEFT WITH GROUP", left)
    pb_after = {(p.athlete_id, p.discipline_id, p.implement): p.result
                for p in PersonalBest.objects.filter(athlete_id__in=ids)}
    print("PB строк было", len(pb_before), "стало", len(pb_after))
    for name in ("Бушунова", "Сидорович", "Гмызо"):
        for p in PersonalBest.objects.filter(athlete__last_name=name, discipline__code__in=["hammer", "shot-put"]):
            print("CHK", name, p.discipline.code, p.result, repr(p.implement))
    if DRY:
        transaction.set_rollback(True)
        print("DRY: откат")
