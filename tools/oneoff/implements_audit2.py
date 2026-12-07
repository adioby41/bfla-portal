# Проверка снарядов, часть 2 (только чтение): в одном виде одного соревнования должен быть один снаряд.
# Пустая пометка = взрослый снаряд. Пометки одного веса с разной группой («молот 4 кг (U16)» и «(U18)») — один снаряд.
import re
from collections import Counter, defaultdict

from apps.athletes.models import ProtocolResult
from apps.athletes.services.protocol_results import ADULT_KG, _parse_kg, adult_section, section_weight

DRY = True
THROWS = r"^(shot-put|discus|javelin|hammer|hurdles|steeple)"


def phys(code: str, sex: str, note: str) -> str:
    base = code.removesuffix("-sh")
    if not note:
        if (base, sex) in ADULT_KG:
            return f"{ADULT_KG[(base, sex)]:g}кг"
        return "взр"
    kg = _parse_kg(note)
    if kg is not None:
        return f"{kg:g}кг"
    cm = re.search(r"(\d+(?:,\d+)?)\s*см", note)
    if cm:
        return cm[1] + "см"
    return note.replace("барьеры ", "")


groups = defaultdict(Counter)
meta = {}
for pk, comp, src, code, sex, label, impl, day, birth in (
        ProtocolResult.objects.filter(discipline__code__regex=THROWS)
        .values_list("pk", "competition", "source", "discipline__code", "athlete__sex", "event_label", "implement",
                     "date", "athlete__birth_date").iterator(chunk_size=5000)):
    key = (comp, src, code, sex, label)
    groups[key][(phys(code, sex, impl), impl)] += 1
    m = meta.setdefault(key, {"day": day, "ages": []})
    if birth:
        m["ages"].append(day.year - birth.year)

real, cosmetic = [], 0
for key, c in groups.items():
    physset = {p for p, _ in c}
    if len(physset) > 1:
        real.append(key)
    elif len({i for _, i in c}) > 1:
        cosmetic += 1
print("EVENTS", len(groups), "одного веса, разная группа в пометке:", cosmetic, "разные снаряды в одном виде:", len(real))
by_year = Counter(meta[k]["day"].year for k in real)
print("REAL BY YEAR", sorted(by_year.items()))
by_kind = Counter()
for key in real:
    comp, src, code, sex, label = key
    adult = adult_section(label, comp)
    w = section_weight(label)
    by_kind[("взрослая" if adult else "детская", "вес в заголовке" if w else "без веса")] += 1
print("REAL KIND", dict(by_kind))
real.sort(key=lambda k: (meta[k]["day"], k))
for key in real:
    comp, src, code, sex, label = key
    a = meta[key]["ages"]
    c = groups[key]
    print("REAL", meta[key]["day"], "|", comp[:60], "|", code, sex, "|", label[:70], "| вес в загол.:",
          section_weight(label) or "-", "| взросл.:", adult_section(label, comp), "|",
          {f"{p}/{i or 'взр'}": n for (p, i), n in c.items()}, "| возраст", min(a) if a else "-", max(a) if a else "-")
print("DRY: только чтение")
