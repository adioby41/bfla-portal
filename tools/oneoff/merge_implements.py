# Объединение снарядов в базе результатов (Дима, 07.12.2026). DRY = True — только показать.
# 1) Пометка снаряда — вес/высота и старшая группа этого веса по нормам (WA для U18/U20): «молот 3 кг (U14)»,
#    «(U16)», «(U18)» у девушек → «молот 3 кг (U18)» (результаты, ЛР, СБ). Дима, 07.12.2026.
# 2) Один вид одного соревнования — один снаряд:
#    вес в заголовке вида («(7,26кг)», «(700гр)») — у всех он; взрослая секция без веса — взрослый у всех;
#    иначе снаряд большинства, если у него не меньше 75 % участников вида. Остальные смешанные виды не трогаем — список.
# 3) ЛР и СБ затронутых спортсменов пересчитываются из протоколов (ЛР с WA и внесённые вручную остаются).
import re
from collections import Counter, defaultdict

from django.db import transaction

from apps.athletes.models import PersonalBest, ProtocolResult, SeasonBest
from apps.athletes.services.protocol_results import (ADULT_KG, AGE_KG, HURDLE_CM, THROW_NAMES, _kg_text, _parse_kg,
                                                     adult_section, rebuild_bests, section_weight)

DRY = True
THROWS = r"^(shot-put|discus|javelin|hammer|hurdles|steeple)"
SHARE = 0.75
GROUPS = ("U14", "U16", "U18", "U20")
TOP_AGE = {"U14": 13, "U16": 15, "U18": 17, "U20": 19}


def max_group(norms: dict, value: float) -> str:
    same = [g for g in GROUPS if g in norms and abs(norms[g] - value) < 0.001]
    if same:
        return same[-1]
    heavier = [g for g in GROUPS if g in norms and norms[g] > value + 0.001]
    return heavier[0] if heavier else ""


def short(note: str, code: str = "", sex: str = "") -> str:
    """Пометка в новом виде: вес/высота + старшая группа этого веса."""
    if not note:
        return ""
    base = code.removesuffix("-sh")
    kg = _parse_kg(note)
    if kg is not None and base in THROW_NAMES:
        tail = max_group(AGE_KG.get((base, sex), {}), kg)
        return f"{THROW_NAMES[base]} {_kg_text(kg)}" + (f" ({tail})" if tail else "")
    cm = re.search(r"(\d+(?:,\d+)?)\s*см", note)
    if cm:
        val = float(cm[1].replace(",", "."))
        for norm in (76.2, 83.8, 91.4, 99.1):           # «99 см», «84 см» в протоколах — это 99,1 и 83,8
            if abs(val - norm) <= 0.5:
                val = norm
        tail = max_group(HURDLE_CM.get((base, sex), {}), val)
        return f"барьеры {val:g} см".replace(".", ",") + (f" ({tail})" if tail else "")
    return note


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
    return "" if kg >= adult - 0.001 else short(f"{kg:g} кг".replace(".", ","), code, sex)


rows = list(ProtocolResult.objects.filter(discipline__code__regex=THROWS)
            .select_related("discipline", "athlete").only("pk", "athlete_id", "athlete__sex", "athlete__birth_date",
                                                          "discipline__code", "competition", "source", "event_label",
                                                          "implement", "date", "result"))
stats = Counter()
new = {}
for r in rows:
    new[r.pk] = short(r.implement, r.discipline.code, r.athlete.sex)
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

# 3) Проверка по возрасту (Дима: U20 не может бросать молот 3 кг): спортсмен старше группы снаряда, а веса в протоколе
#    нет — снаряд его возраста по нормам. Вес из протокола не трогаем (прав протокол), ветеранов 35+ тоже.
from datetime import date as _date  # noqa: E402
from apps.athletes.services.protocol_results import implement_note  # noqa: E402

age_fix = Counter()
for r in rows:
    m = re.search(r"\((U\d\d)\)$", new[r.pk])
    b = r.athlete.birth_date
    if not (m and b) or section_weight(r.event_label):
        continue
    age = r.date.year - b.year
    if age <= TOP_AGE[m[1]] or age >= 35:
        continue
    own = short(implement_note(r.discipline.code, r.athlete.sex, b, r.date), r.discipline.code, r.athlete.sex)
    if own != new[r.pk]:
        age_fix[(r.discipline.code.removesuffix("-sh"), r.athlete.sex, new[r.pk], own or "взрослый")] += 1
        if r.date.year >= 2025:
            print("AGEFIX", r.date, r.competition[:50], "|", r.event_label[:45], "|", r.athlete, b, r.result,
                  repr(new[r.pk]), "→", repr(own))
        new[r.pk] = own
for k, v in sorted(age_fix.items()):
    print("AGEFIXKIND", v, k)
print("STAT 3. снаряд по возрасту (старше группы, веса в протоколе нет)", sum(age_fix.values()))

# Остались старше группы (вес из протокола или ветераны) — показать
old = Counter()
for r in rows:
    m = re.search(r"\((U\d\d)\)$", new[r.pk])
    if m and r.athlete.birth_date and r.date.year - r.athlete.birth_date.year > TOP_AGE[m[1]]:
        hdr = bool(section_weight(r.event_label))
        old[(r.discipline.code.removesuffix("-sh"), r.athlete.sex, new[r.pk], r.date.year - r.athlete.birth_date.year,
             "вес в заголовке" if hdr else "вес не указан")] += 1
        if r.date.year >= 2025:
            print("OLDER", r.date, r.competition[:50], "|", r.event_label[:50], "|", r.athlete, r.athlete.birth_date,
                  r.result, repr(new[r.pk]))
for k, v in sorted(old.items()):
    print("AGE", v, k)
print("AGE TOTAL", sum(old.values()))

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
        fix = [b for b in model.objects.exclude(implement="").select_related("discipline", "athlete")
               if short(b.implement, b.discipline.code, b.athlete.sex) != b.implement]
        for b in fix:
            b.implement = short(b.implement, b.discipline.code, b.athlete.sex)
        model.objects.bulk_update(fix, ["implement"], batch_size=2000)
        print("LABELS", model.__name__, len(fix))
    print("LABELS NOW", sorted(Counter(ProtocolResult.objects.exclude(implement="").values_list(
        "discipline__code", "athlete__sex", "implement")).items()))
    pb_after = {(p.athlete_id, p.discipline_id, p.implement): p.result
                for p in PersonalBest.objects.filter(athlete_id__in=ids)}
    print("PB строк было", len(pb_before), "стало", len(pb_after))
    for name in ("Бушунова", "Сидорович", "Гмызо"):
        for p in PersonalBest.objects.filter(athlete__last_name=name, discipline__code__in=["hammer", "shot-put"]):
            print("CHK", name, p.discipline.code, p.result, repr(p.implement))
    if DRY:
        transaction.set_rollback(True)
        print("DRY: откат")
