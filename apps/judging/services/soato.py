"""Разбор классификатора СОАТО Белстата в населённые пункты. Чистые функции.

Код СОАТО из 10 цифр: первая цифра область (1 Брестская … 5 г. Минск … 7 Могилёвская), цифры 2–4 район или
город областного подчинения, 5–7 сельсовет или поссовет, 8–10 населённый пункт.
"""

import re
from dataclasses import dataclass

REGION_BY_DIGIT = {
    "1": "Брестская", "2": "Витебская", "3": "Гомельская", "4": "Гродненская",
    "5": "г.Минск", "6": "Минская", "7": "Могилевская",
}

KINDS = ("г.", "гп", "г.п.", "рп", "кп", "аг.", "д.", "п.", "пос.", "х.", "с.", "ст.", "хут.")
_KIND_RE = re.compile(r"^(" + "|".join(re.escape(k) for k in sorted(KINDS, key=len, reverse=True)) + r")\s*", re.I)
# Административные единицы, а не населённые пункты
_UNITS = ("сельсовет", "поссовет", "район", "область", "горсовет")


@dataclass(frozen=True)
class Place:
    code: str
    name: str
    kind: str
    district: str
    region: str


def split_kind(name: str, kind: str = "") -> tuple[str, str]:
    name = " ".join((name or "").split())
    if kind:
        return name, kind.strip()
    m = _KIND_RE.match(name)
    if m:
        return name[m.end():].strip(), m.group(1).lower()
    return name, ""


def _is_unit(name: str) -> bool:
    low = name.lower()
    return any(w in low for w in _UNITS)


def parse(rows) -> list[Place]:
    """rows: пары или тройки (код, название[, вид]). Возвращает населённые пункты с районом и областью."""
    clean = []
    for row in rows:
        code = re.sub(r"\D", "", str(row[0] or ""))
        if len(code) != 10 or code[0] not in REGION_BY_DIGIT:
            continue
        clean.append((code, str(row[1] or "").strip(), str(row[2]).strip() if len(row) > 2 and row[2] else ""))
    districts = {code[:4]: name for code, name, _ in clean if code[4:] == "000000" and "район" in name.lower()}
    places = []
    for code, raw, kind in clean:
        if code[1:] == "0" * 9:          # сама область
            continue
        name, kind = split_kind(raw, kind)
        if not name or _is_unit(name) and not kind:
            continue
        region = REGION_BY_DIGIT[code[0]]
        district = "" if code[0] == "5" else districts.get(code[:4], "")
        places.append(Place(code, name, kind, district, region))
    return places
