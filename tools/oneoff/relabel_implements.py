# Вес снаряда и барьеров в результатах протоколов — по группе соревнований, а не по возрасту спортсмена (Дима, 05.12.2026).
# Меняется только пометка, поставленная по возрасту (в протоколе веса не было): если в заголовке вида или названии
# (заголовок вида) есть годы рождения группы («2010-2011 г.р.») или «U16», группа и снаряд берутся оттуда. Затем ЛР и СБ этих
# спортсменов пересчитываются. DRY = True — только показать.
import re
from collections import Counter
from datetime import date

from django.db import transaction

from apps.athletes.models import PersonalBest, ProtocolResult, SeasonBest
from apps.athletes.services.protocol_results import adult_section, implement_note, rebuild_bests

DRY = True
from apps.athletes.services.protocol_results import _kg_text

SECTION_UGROUP = re.compile(r"\bU\s?(14|16|18|20)\b", re.I)
SECTION_KG = re.compile(r"(?<![\d,.\-–])(\d{1,3}(?:[,.]\d{1,3})?)\s*(кг|гр|г)\b\.?(?!\s*(р|г))")
SHORT_RANGE = re.compile(r"\b((?:19|20)\d\d)\s*[-–]\s*(\d\d)\b")
SECTION_YEARS = re.compile(r"(?<!\d)((?:19|20)\d\d)(?!\d)")


def section_weight(section: str) -> str:
    """Вес снаряда из заголовка вида: «Метание молота (3кг)», «копьё (700гр)», «диск (0,750 гр)». Пусто — не указан."""
    m = SECTION_KG.search(section or "")
    if not m:
        return ""
    num = float(m[1].replace(",", "."))
    kg = num if m[2] == "кг" or num < 10 else num / 1000           # «0,750 гр» — это килограммы
    return _kg_text(kg) if 0.3 <= kg <= 8 else ""


def _section_years(text: str, day: date) -> list[int]:
    text = SHORT_RANGE.sub(lambda m: f"{m[1]}-{int(m[1][:2]) + (int(m[2]) < int(m[1][2:])):02d}{m[2]}", text or "")
    return [int(y) for y in SECTION_YEARS.findall(text) if 7 <= day.year - int(y) <= 19]


def section_age(section: str, day: date, birth: date, competition: str = "") -> int | None:
    """Возраст группы соревнований (Дима, 05.12.2026: вес снаряда и барьеров — по группе, один вид — один вес).
    «юноши 2010-2011 г.р.» — по старшему году (2026: 16 лет, U18); «U16» — верхний возраст группы. Годы из заголовка
    вида, а если их там нет — из названия соревнования (только узкий диапазон, до 3 лет). Младший в старшей группе
    бросает снаряд группы; старше группы — не его группа. None — группу не понять, снаряд по возрасту спортсмена."""
    m = SECTION_UGROUP.search(section or "")
    if m:
        top = int(m[1]) - 1
        return top if day.year - birth.year <= top else None
    years = _section_years(section, day)
    if not years and not SECTION_UGROUP.search(competition or ""):
        years = _section_years(competition, day)
        years = years if years and max(years) - min(years) <= 2 else []
    if not years or birth.year < min(years):
        return None
    return day.year - min(years)


qs = (ProtocolResult.objects.filter(discipline__code__regex=r"^(shot-put|discus|javelin|hammer|hurdles|steeple)")
      .select_related("athlete", "discipline"))
stats, changed, examples = Counter(), [], Counter()
for r in qs.iterator(chunk_size=5000):
    a, code = r.athlete, r.discipline.code
    if not a.birth_date:
        continue
    adult = adult_section(r.event_label, r.competition)
    guess = implement_note(code, a.sex, a.birth_date, r.date, "", adult=adult)
    if r.implement != guess:
        stats["вес из протокола: не трогаем"] += 1
        continue
    age = section_age(r.event_label, r.date, a.birth_date, r.competition)
    weight = section_weight(r.event_label) if code.removesuffix("-sh") in ("shot-put", "discus", "javelin", "hammer") else ""
    if age is None and not weight:
        stats["группа не указана"] += 1
        continue
    birth = a.birth_date if age is None else date(r.date.year - age, 1, 1)
    new = implement_note(code, a.sex, birth, r.date, weight, adult=adult)
    if new == r.implement:
        stats["совпадает"] += 1
        continue
    stats["меняется"] += 1
    key = (code.removesuffix("-sh"), r.implement, new)
    examples[key] += 1
    if examples[key] <= 1 and len(examples) <= 40:
        print("EX", a, a.birth_date, r.date, code, r.result, repr(r.implement), "→", repr(new), "|", r.event_label[:60], "|", r.competition[:50])
    r.implement = new
    changed.append(r)
for k, v in sorted(stats.items()):
    print("STAT", k, v)
for k, v in examples.most_common(40):
    print("KIND", v, k)
ids = {r.athlete_id for r in changed}
print("ATHLETES", len(ids))
with transaction.atomic():
    ProtocolResult.objects.bulk_update(changed, ["implement"], batch_size=2000)
    pb_before = {(p.athlete_id, p.discipline_id): p.result for p in PersonalBest.objects.filter(athlete_id__in=ids)}
    # ЛР/СБ из протоколов этих спортсменов заново (ЛР с WA и внесённые вручную остаются)
    PersonalBest.objects.filter(athlete_id__in=ids, source="").delete()
    SeasonBest.objects.filter(athlete_id__in=ids, source="").delete()
    print("REBUILD", dict(rebuild_bests(ids)))
    pb_after = {(p.athlete_id, p.discipline_id): p.result for p in PersonalBest.objects.filter(athlete_id__in=ids)}
    diff = [k for k in pb_before if pb_before[k] != pb_after.get(k)]
    print("PB changed", len(diff))
    from apps.athletes.models import Athlete
    for name in ("Бушунова", "Сидорович", "Гмызо", "Автомонова", "Анисковец"):
        for p in PersonalBest.objects.filter(athlete__last_name=name, discipline__code__in=["hammer", "shot-put"]):
            print("CHK", name, p.discipline.code, p.result, repr(p.implement))
    if DRY:
        transaction.set_rollback(True)
        print("DRY: откат")
