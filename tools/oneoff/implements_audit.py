# Проверка снарядов в базе результатов (Дима, 07.12.2026): только чтение, ничего не пишет.
# 1) все пометки снарядов и их число; 2) пометки одного веса в разной записи («молот 4 кг» и «молот 4 кг (U16)»);
# 3) один вид одного соревнования с разными снарядами; 4) взрослые соревнования с детскими снарядами;
# 5) детские соревнования со взрослым снарядом; 6) виды соревнований портала.
import re
from collections import Counter, defaultdict

from apps.athletes.models import PersonalBest, ProtocolResult, SeasonBest
from apps.athletes.services.protocol_results import _parse_kg, adult_section

DRY = True

THROWS = r"^(shot-put|discus|javelin|hammer|hurdles|steeple|weight|ball)"


def norm(note: str) -> str:
    """Ключ снаряда: вид + вес (или высота барьеров), без группы."""
    kg = _parse_kg(note)
    name = (note or "").split(" ")[0]
    if kg is not None:
        return f"{name} {kg:g}"
    cm = re.search(r"(\d+(?:,\d+)?)\s*см", note or "")
    return f"{name} {cm[1]}см" if cm else note


print("== 1. Пометки снарядов (ProtocolResult / ЛР / СБ)")
pr = Counter(ProtocolResult.objects.filter(discipline__code__regex=THROWS).values_list("discipline__code", "implement"))
pb = Counter(PersonalBest.objects.filter(discipline__code__regex=THROWS).values_list("discipline__code", "implement"))
sb = Counter(SeasonBest.objects.filter(discipline__code__regex=THROWS).values_list("discipline__code", "implement"))
for key in sorted(set(pr) | set(pb) | set(sb)):
    print("IMPL", key[0], repr(key[1]), pr[key], pb[key], sb[key])

print("== 2. Один вес, разная запись")
by_norm = defaultdict(set)
for code, note in set(pr) | set(pb) | set(sb):
    if note:
        by_norm[(code.removesuffix("-sh"), norm(note))].add(note)
for k, notes in sorted(by_norm.items()):
    if len(notes) > 1:
        print("DUP", k, sorted(notes))
odd = sorted({n for _, n in set(pr) | set(pb) | set(sb) if n and _parse_kg(n) is None and "см" not in n})
print("NOWEIGHT", odd)

print("== 3. Один вид соревнования — разные снаряды")
groups = defaultdict(Counter)
info = {}
qs = (ProtocolResult.objects.filter(discipline__code__regex=THROWS)
      .values_list("competition", "source", "discipline__code", "athlete__sex", "event_label", "implement", "date",
                   "athlete__birth_date"))
ages = defaultdict(list)
for comp, src, code, sex, label, impl, day, birth in qs.iterator(chunk_size=5000):
    key = (comp, src, code, sex, label)
    groups[key][impl] += 1
    info[key] = day
    if birth:
        ages[key].append(day.year - birth.year)
mixed = 0
for key, c in sorted(groups.items(), key=lambda kv: (str(info[kv[0]]), kv[0])):
    if len(c) > 1:
        mixed += 1
        if mixed <= 400:
            a = ages[key]
            print("MIX", info[key], "|", key[0][:70], "|", key[1][:40], "|", key[2], key[3], "|", key[4][:60], "|",
                  dict(c), "| возраст", min(a) if a else "-", max(a) if a else "-")
print("MIXED TOTAL", mixed, "из", len(groups))

print("== 4. Взрослые соревнования/секции с детскими снарядами")
adult_bad = Counter()
for key, c in groups.items():
    comp, src, code, sex, label = key
    if adult_section(label, comp):
        for impl, n in c.items():
            if impl:
                adult_bad[(str(info[key]), comp[:70], code, sex, label[:50], impl)] += n
for k, n in sorted(adult_bad.items()):
    print("ADULTKID", n, k)
print("ADULTKID TOTAL", sum(adult_bad.values()))

print("== 5. Детские секции (заголовок с группой/годами) со взрослым снарядом у детей")
kid = re.compile(r"юнош|девуш|юниор|U\s?\d\d|\d{4}\s*(-|–|и|,)\s*\d{4}|\d{4}\s*г\.?\s*р|мальч|девоч", re.I)
kid_bad = Counter()
for key, c in groups.items():
    comp, src, code, sex, label = key
    if (kid.search(label) or kid.search(comp)) and not adult_section(label, comp) and c.get(""):
        a = ages[key]
        if a and max(a) <= 19:
            kid_bad[(str(info[key]), comp[:70], code, sex, label[:60])] = (c[""], dict(c))
for k, v in sorted(kid_bad.items()):
    print("KIDADULT", v, k)
print("KIDADULT TOTAL", len(kid_bad))

print("== 6. Соревнования портала: виды метаний и барьеров")
from apps.competitions.models import CompetitionEvent  # noqa: E402

for e in (CompetitionEvent.objects.filter(discipline__code__regex=THROWS)
          .select_related("competition", "discipline", "age_group").order_by("competition_id", "discipline__sort_order")):
    impls = Counter(ProtocolResult.objects.filter(source__startswith=f"portal:{e.competition_id}:{e.pk}")
                    .values_list("implement", flat=True))
    print("PORTAL", e.competition_id, e.competition.name[:50], "|", e.discipline.code, e.sex,
          e.age_group.category, e.age_group.birth_year_from, e.age_group.birth_year_to, "| implement=", repr(e.implement), "|", dict(impls))
print("DRY: только чтение")
