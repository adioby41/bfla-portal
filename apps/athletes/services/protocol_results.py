"""Загрузка результатов из архивных протоколов (PDF → текст → разбор) в карточки спортсменов.

Запись разбора: фамилия, имя, дата рождения, пол из заголовка вида, код дисциплины, результат и число, ветер, дата,
соревнование, заголовок вида, раунд, место, файл. Спортсмен находится по фамилии, имени и дате рождения (ё = е),
только если такой один. Строка не берётся, если пол в заголовке вида не совпал с полом спортсмена: значит, вид
в протоколе определился неверно. Повторная загрузка не создаёт дублей."""

from __future__ import annotations

import re
from collections import Counter
from datetime import date
from decimal import Decimal

from django.db import transaction

from apps.competitions.models import Discipline

from ..models import Athlete, PersonalBest, ProtocolResult, SeasonBest, is_hand_timed

EXCLUDE = re.compile(r"master|ветеран|топаем", re.I)
# Тестирования и многоборья: в строке несколько испытаний или очки, результат вида из них не вытащить
TEST_FILES = re.compile(r"школиад|300\s*талант|спартакиада\s*уор|связк|многобор|combined", re.I)
TEST_HEADERS = re.compile(r"связк|бросок|подтяг|с\s*места|тест|многобор|челноч|наклон|пресс", re.I)
BAD_TIME = re.compile(r"^(?:\d+:)?\d+:[6-9]\d")      # «2:91.64», «14:91.43» — опечатка в протоколе
FIELD_CODES = {"high-jump", "pole-vault", "long-jump", "triple-jump", "shot-put", "discus", "javelin", "hammer"}
BAD_SHARE = 0.05          # если в виде протокола столько результатов «лучше рекорда» — вид разобран неверно


def record_bounds() -> dict:
    """Лучшие национальные результаты: {(код без -sh, пол, категория): число}. Категория: RB (вместе с ВНД), U20, U18."""
    from ..models import NationalRecord

    bounds = {}
    for r in NationalRecord.objects.select_related("discipline").exclude(value=None):
        cat = "RB" if r.category in ("RB", "VND", "U23") else r.category
        key = (r.discipline.code.removesuffix("-sh"), r.sex, cat)
        lower = r.discipline.lower_is_better
        if key not in bounds or (r.value < bounds[key] if lower else r.value > bounds[key]):
            bounds[key] = r.value
    return bounds


def beyond_record(bounds: dict, code: str, sex: str, lower: bool, value: Decimal, birth: date, day: date) -> bool:
    """Результат лучше национального рекорда своей возрастной категории: это ошибка разбора, а не результат.
    Младшим 16 лет граница от рекорда U18 строже (у 14–15 лет на 2–7 %, у 13 лет и младше на 5–15 %)."""
    base, age = code.removesuffix("-sh"), day.year - birth.year
    order = ["U18", "U20", "RB"] if age < 18 else ["U20", "RB"] if age < 20 else ["RB"]
    bound = next((bounds[(base, sex, c)] for c in order if (base, sex, c) in bounds), None)
    if bound is None:
        return False
    if age <= 15:
        time_k, dist_k = (Decimal("1.05"), Decimal("0.85")) if age <= 13 else (Decimal("1.02"), Decimal("0.93"))
        bound = bound * time_k if lower else bound * dist_k
    return value < bound if lower else value > bound

# --- снаряд в метаниях ---------------------------------------------------------------------------------------------

THROW_NAMES = {"shot-put": "ядро", "discus": "диск", "javelin": "копьё", "hammer": "молот"}
ADULT_KG = {("shot-put", "M"): 7.26, ("shot-put", "F"): 4, ("discus", "M"): 2, ("discus", "F"): 1,
            ("javelin", "M"): 0.8, ("javelin", "F"): 0.6, ("hammer", "M"): 7.26, ("hammer", "F"): 4}
# U20 и U18 — правила WA (TR 32); U16 и U14 — нормы федерации
AGE_KG = {("shot-put", "M"): {"U14": 3, "U16": 4, "U18": 5, "U20": 6},
          ("discus", "M"): {"U14": 1, "U16": 1, "U18": 1.5, "U20": 1.75},
          ("javelin", "M"): {"U14": 0.5, "U16": 0.7, "U18": 0.7, "U20": 0.8},
          ("hammer", "M"): {"U14": 3, "U16": 4, "U18": 5, "U20": 6},
          ("shot-put", "F"): {"U14": 2, "U16": 3, "U18": 3, "U20": 4},
          ("discus", "F"): {"U14": 0.75, "U16": 0.75, "U18": 1, "U20": 1},
          ("javelin", "F"): {"U14": 0.4, "U16": 0.5, "U18": 0.5, "U20": 0.6},
          ("hammer", "F"): {"U14": 2, "U16": 3, "U18": 3, "U20": 4}}


def _kg_text(kg: float) -> str:
    return f"{round(kg * 1000)} г" if kg < 1 else f"{kg:g} кг".replace(".", ",")


def _parse_kg(text: str) -> float | None:
    m = re.search(r"(\d+(?:,\d+)?)\s*(кг|г)\b", text or "")
    if not m:
        return None
    num = float(m[1].replace(",", "."))
    return num if m[2] == "кг" else num / 1000


def age_group(birth: date, day: date) -> str:
    age = day.year - birth.year
    return "U14" if age <= 13 else "U16" if age <= 15 else "U18" if age <= 17 else "U20" if age <= 19 else ""


# Барьеры: высота ниже взрослой. Мужчины: 60/110 м с/б — у юниоров (U20) и младше; 400 м с/б — у юношей (U18) и
# младше; 100 и 300 м с/б — юношеские дистанции. Женщины: 60/100 м с/б — у девушек (U18) и младше.
HURDLES_YOUTH = {("hurdles-60", "M"): 20, ("hurdles-110", "M"): 20, ("hurdles-400", "M"): 18,
                 ("hurdles-100", "M"): 20, ("hurdles-300", "M"): 18,
                 ("hurdles-60", "F"): 18, ("hurdles-100", "F"): 18, ("hurdles-300", "F"): 18}
# Высота барьеров, см: U18 и U20 — правила WA (TR 22, TR 23 — препятствия), U14 — нормы федерации
# (60 и 300 м с/б — 76,2 см у юношей и девушек); для U16 норм нет — только группа
HURDLE_CM = {("hurdles-60", "M"): {"U14": 76.2, "U18": 91.4, "U20": 99.1},
             ("hurdles-110", "M"): {"U18": 91.4, "U20": 99.1},
             ("hurdles-400", "M"): {"U18": 83.8}, ("hurdles-300", "M"): {"U14": 76.2, "U18": 83.8},
             ("hurdles-60", "F"): {"U14": 76.2, "U18": 76.2}, ("hurdles-100", "F"): {"U18": 76.2},
             ("hurdles-300", "F"): {"U14": 76.2},
             ("steeple-2000", "M"): {"U18": 83.8}, ("steeple-3000", "M"): {"U18": 83.8}}
GROUP_RANK = {"U14": 0.1, "U16": 0.2, "U18": 0.3, "U20": 0.35}


def hurdles_text(code: str, sex: str, group: str) -> str:
    cm = HURDLE_CM.get((code, sex), {}).get(group)
    # Один снаряд — одна пометка: высота и старшая группа с этой высотой («барьеры 76,2 см (U18)»)
    if not cm:
        return f"барьеры {group}"
    tail = max_group(HURDLE_CM.get((code, sex), {}), cm)
    return f"барьеры {cm:g} см".replace(".", ",") + (f" ({tail})" if tail else "")


GROUPS = ("U14", "U16", "U18", "U20")


def max_group(norms: dict, value: float) -> str:
    """Старшая группа, у которой норма снаряда/барьеров равна value («молот 3 кг» у девушек — U18).
    Нестандартный вес — младшая группа, у которой норма больше (копьё 600 г у юношей — U16)."""
    same = [g for g in GROUPS if g in norms and abs(norms[g] - value) < 0.001]
    if same:
        return same[-1]
    heavier = [g for g in GROUPS if g in norms and norms[g] > value + 0.001]
    return heavier[0] if heavier else ""


def throw_text(code: str, sex: str, kg: float) -> str:
    """«молот 4 кг (U16)»: вес и старшая группа, которая по нормам (WA для U18/U20) бросает этот вес."""
    tail = max_group(AGE_KG.get((code, sex), {}), kg)
    return f"{THROW_NAMES[code]} {_kg_text(kg)}" + (f" ({tail})" if tail else "")


YOUTH_SECTION = re.compile(r"юниор|юнош|девуш|подрост|мальч|девоч|\bU\s?\d\d|\d{4}\s*(-|–|и|,)\s*\d{4}|\d{4}\s*г\.?\s*р|и\s+моложе|младш|старш", re.I)
ADULT_SECTION = re.compile(r"мужчин|женщин|\bmen\b|\bwomen\b", re.I)
ADULT_COMPETITION = re.compile(r"(чемпионат|кубок)\w*\s+(республики\s+беларусь|рб|беларуси)", re.I)
YOUTH_COMPETITION = re.compile(r"юнош|девуш|юниор|подрост|мальч|девоч|\bU\s?\d\d|\d{4}\s*[-–]\s*\d{4}\s*г", re.I)


WALK_METRES = re.compile(r"(\d{1,2})\s?000\s*(м\b|м\.|метр|m\b)|(\d{1,2}),000\s*metres", re.I)


def walk_code(code: str, header: str, indoor: bool = False) -> str:
    """Ходьба: в заголовке метры («10000 м», «3000м с/х») — стадион (walk-10000), в манеже — walk-10000-sh;
    километры — шоссе (walk-10km)."""
    m = re.fullmatch(r"walk-(\d+)km", code or "")
    if not m or int(m.group(1)) * 1000 not in (2000, 3000, 5000, 10000, 20000):
        return code
    if not WALK_METRES.search(header or ""):
        return code
    metres = int(m.group(1)) * 1000
    return f"walk-{metres}-sh" if indoor and metres in (3000, 5000, 10000) else f"walk-{metres}"


def adult_section(header: str, competition: str = "") -> bool:
    """Секция протокола взрослая: «Мужчины»/«Женщины» или чемпионат/кубок РБ — без пометок юниоров, юношей и годов рождения.
    Тогда снаряд и барьеры взрослые, даже если спортсмен по возрасту юниор: вес определяет соревнование."""
    if YOUTH_SECTION.search(header or ""):
        return False
    if ADULT_SECTION.search(header or ""):
        # «Мужчины» в юношеских соревнованиях (Олимпийские дни молодёжи) — это просто пол, снаряд по возрасту
        return not (YOUTH_COMPETITION.search(competition or "") and not re.search(r"чемпионат|кубок", competition or "", re.I))
    return bool(ADULT_COMPETITION.search(competition or "")) and not re.search(r"первенств|юниор|юнош|U\d\d", competition or "", re.I)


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


def implement_note(code: str, sex: str, birth: date, day: date, weight: str = "", adult: bool = False,
                   section: str = "", competition: str = "") -> str:
    """Пометка невзрослого снаряда или барьеров с возрастной группой. Пусто — взрослые.
    Вес из протокола главнее всего; без веса во взрослой секции (adult) — взрослый снаряд, иначе — по возрасту
    группы соревнований (section: «юноши 2010-2011 г.р.», «U16»), а если её не понять — по возрасту спортсмена."""
    if not weight and code.removesuffix("-sh") in THROW_NAMES:
        weight = section_weight(section)                                  # «Метание молота (3кг)» в заголовке
    age = section_age(section, day, birth, competition)
    age = day.year - birth.year if age is None else age
    group = "" if adult and not weight else age_group(date(day.year - age, 1, 1), day)
    code = code.removesuffix("-sh")
    if code.startswith("hurdles"):
        limit = HURDLES_YOUTH.get((code, sex))
        return hurdles_text(code, sex, group) if limit and group and age < limit else ""
    if code.startswith("steeple"):
        # у юношей до 18 лет препятствия ниже (0,838 м), у женщин высота одна для всех
        return hurdles_text(code, sex, group) if sex == "M" and group and age < 18 else ""
    if code not in THROW_NAMES or (code, sex) not in ADULT_KG:
        return ""
    adult, name = ADULT_KG[(code, sex)], THROW_NAMES[code]
    # Пометка — вес и старшая группа этого веса («молот 4 кг (U16)»): один снаряд — одна строка ЛР (Дима, 07.12.2026)
    kg = _parse_kg(weight)
    if kg is not None and kg <= adult + 0.001:
        return "" if kg >= adult - 0.001 else throw_text(code, sex, kg)
    if not group:                                 # веса в протоколе нет (или он невозможен): по возрасту
        return ""
    kg = AGE_KG[(code, sex)][group]
    return "" if kg >= adult - 0.001 else throw_text(code, sex, kg)


def implement_rank(note: str) -> float:
    """Чем больше, тем «взрослее»: взрослые выше всех, затем по весу снаряда, затем по возрастной группе."""
    if not note:
        return 100.0
    kg = _parse_kg(note)
    if kg:
        return kg
    group = re.search(r"U\d\d", note)
    return GROUP_RANK.get(group[0], 0.0) if group else 0.0


def _norm(s: str) -> str:
    return (s or "").lower().replace("ё", "е").strip()


def collapse_repeats(records) -> tuple[list, int]:
    """Итоговая таблица и таблица попыток одного вида дают две строки одного старта, иногда с соседними датами.
    Одинаковый результат спортсмена в виде одного протокола с датами в пределах 2 дней — один старт:
    остаётся строка с местом (её дата), иначе — более ранняя."""
    groups: dict[tuple, list] = {}
    for rec in records:
        key = (rec.get("file", ""), _norm(rec["last"]), _norm(rec["first"]), rec["dob"], rec["code"], rec["result"])
        groups.setdefault(key, []).append(rec)
    out, dropped = [], 0
    for items in groups.values():
        items.sort(key=lambda r: (r.get("date") or "", r.get("place") is None))
        kept: list = []
        for rec in items:
            # итоговая таблица (без раунда) и таблица забега/финала — один старт; два разных раунда — два старта
            twin = next((k for k in kept if rec.get("date") and k.get("date") and
                         abs((date.fromisoformat(rec["date"]) - date.fromisoformat(k["date"])).days) <= 2 and
                         (k.get("round", "") == rec.get("round", "") or "" in (k.get("round", ""), rec.get("round", "")))),
                        None)
            if twin is None:
                kept.append(dict(rec))
                continue
            dropped += 1
            if twin.get("place") is None and rec.get("place") is not None:
                twin["place"], twin["date"] = rec["place"], rec["date"]
            if not twin.get("round") and rec.get("round"):
                twin["round"] = rec["round"]          # итоговая строка + строка финала: остаётся метка «финал»
        out.extend(kept)
    return out, dropped


def _find(rec, index, by_year, stats) -> list:
    """Спортсмен по фамилии (или прежней), имени и дате рождения. Если такого нет — по году рождения, когда в базе
    ровно один такой человек: в старых протоколах бывает только год («Герман Эльвира 1997») или дата с ошибкой.
    Российские старты по году не привязываются: там легко попасть на однофамильца."""
    key = (_norm(rec["last"]), _norm(rec["first"]))
    found = index.get(key + (rec.get("dob") or "",), []) if rec.get("dob") else []
    if found or "в России" in rec.get("file", ""):
        return found
    year = rec.get("yob") or (int(rec["dob"][:4]) if rec.get("dob") else None)
    same = {f[0]: f for f in by_year.get(key + (year,), [])} if year else {}
    if len(same) == 1:
        if stats is not None:
            stats["найден по году рождения"] += 1
        return list(same.values())
    return []


def fix_final_copies(records) -> int:
    """В таблице финала бывает колонка с предварительным результатом, и в финал попадает время забега.
    Если то же время есть и в «финале», и в «забегах» — это забег: копия из финала убирается, а строка итоговой
    таблицы (без раунда) с другим временем становится финалом."""
    groups: dict[tuple, list] = {}
    for rec in records:
        groups.setdefault((rec.get("file", ""), _norm(rec["last"]), _norm(rec["first"]), rec.get("dob") or rec.get("yob"),
                           rec["code"]), []).append(rec)
    drop = set()
    for rows in groups.values():
        heats = {r["result"] for r in rows if r.get("round") == "забеги"}
        copies = [r for r in rows if r.get("round") == "финал" and r["result"] in heats]
        if not copies:
            continue
        drop.update(id(r) for r in copies)
        plain = [r for r in rows if not r.get("round") and r["result"] not in heats]
        if not any(r.get("round") == "финал" and id(r) not in drop for r in rows) and len(plain) == 1:
            plain[0]["round"] = "финал"
    records[:] = [r for r in records if id(r) not in drop]
    return len(drop)


def blank_single_round(records) -> int:
    """Раунд пишется, только если в виде протокола было два-три раунда. Один раунд («забеги» без финала,
    один «финал») — поле пустое."""
    rounds: dict[tuple, set] = {}
    for rec in records:
        rounds.setdefault((rec.get("file", ""), rec["code"], rec.get("sex", "")), set()).add(rec.get("round", ""))
    changed = 0
    for rec in records:
        if rec.get("round") and len(rounds[(rec.get("file", ""), rec["code"], rec.get("sex", ""))] - {""}) < 2:
            rec["round"] = ""
            changed += 1
    return changed


def load(records, *, dry_run: bool = False) -> Counter:
    stats = Counter()
    records = list(records)
    stats["финал = забег: копия убрана"] += fix_final_copies(records)
    records, dropped = collapse_repeats(records)
    stats["повтор старта в протоколе"] += dropped
    stats["один раунд: раунд не пишется"] += blank_single_round(records)
    for rec in records:                       # в технических видах нет забегов: квалификация и финал
        if rec.get("round") == "забеги" and rec["code"].removesuffix("-sh") in FIELD_CODES:
            rec["round"] = "квалификация"
        rec["code"] = walk_code(rec["code"], rec.get("header", ""), indoor=bool(rec.get("indoor"))
                                or bool(re.search(r"помещ|манеж", rec.get("comp", ""), re.I)))
    disciplines = {d.code: d for d in Discipline.objects.all()}
    index: dict[tuple, list[tuple[int, str, date]]] = {}
    by_year: dict[tuple, list[tuple[int, str, date]]] = {}
    for pk, last, first, dob, sex, former in (Athlete.objects.exclude(status=Athlete.Status.GUEST)
                                              .values_list("pk", "last_name", "first_name", "birth_date", "sex",
                                                           "former_names")):
        names = {_norm(last)} | {_norm(n) for n in (former or "").split(",") if n.strip()}
        for name in names:      # прежние фамилии (брак, развод): старые протоколы тоже находят спортсмена
            index.setdefault((name, _norm(first), dob.isoformat()), []).append((pk, sex, dob))
            by_year.setdefault((name, _norm(first), dob.year), []).append((pk, sex, dob))
    existing = set(ProtocolResult.objects.values_list("athlete_id", "discipline_id", "date", "result", "round"))
    # без раунда: запись итоговой таблицы и запись забега с тем же результатом — один старт
    existing_any = {k[:4] for k in existing}
    existing_plain = {k[:4] for k in existing if k[4] == ""}
    bounds = record_bounds()
    # Первый проход: какие виды протоколов разобраны неверно (много «рекордов»)
    block_total, block_bad = Counter(), Counter()
    checked = []
    for rec in records:
        if EXCLUDE.search(rec.get("file", "")):
            stats["ветераны / Топаем-Бегаем"] += 1
            continue
        if BAD_TIME.search(rec.get("result", "")):
            stats["невозможное время (секунд 60 и больше)"] += 1
            continue
        if TEST_FILES.search(rec.get("file", "")) or TEST_HEADERS.search(rec.get("header", "")):
            stats["тестирования и многоборья"] += 1
            continue
        found = _find(rec, index, by_year, stats)
        discipline = disciplines.get(rec["code"])
        block = (rec.get("file", ""), rec.get("header", ""), rec["code"])
        bad = False
        if len(found) == 1 and discipline is not None and rec.get("date") and rec.get("value") is not None:
            value = Decimal(str(rec["value"])).quantize(Decimal("0.001"))
            bad = beyond_record(bounds, rec["code"], found[0][1], discipline.lower_is_better, value, found[0][2],
                                date.fromisoformat(rec["date"]))
        block_total[block] += 1
        block_bad[block] += bad
        checked.append((rec, block, bad))
    broken = {b for b, n in block_total.items() if block_bad[b] / n > BAD_SHARE}
    new = []
    for rec, block, bad in checked:
        if block in broken:
            stats["вид в протоколе разобран неверно"] += 1
            continue
        if bad:
            stats["лучше рекорда своей категории"] += 1
            continue
        found = _find(rec, index, by_year, None)
        if len(found) != 1:
            stats["нет в базе" if not found else "несколько в базе"] += 1
            continue
        pk, sex, birth = found[0]
        if rec.get("sex") and rec["sex"] != sex:
            stats["пол вида ≠ пол спортсмена"] += 1
            continue
        discipline = disciplines.get(rec["code"])
        if discipline is None or not rec.get("date"):
            stats["нет дисциплины или даты"] += 1
            continue
        value = Decimal(str(rec["value"])).quantize(Decimal("0.001")) if rec.get("value") is not None else None
        day = date.fromisoformat(rec["date"])
        key = (pk, discipline.pk, day, rec["result"][:20], rec.get("round", "")[:20])
        if key in existing or (key[4] == "" and key[:4] in existing_any) or key[:4] in existing_plain:
            stats["уже есть"] += 1
            continue
        existing.add(key)
        existing_any.add(key[:4])
        if key[4] == "":
            existing_plain.add(key[:4])
        wind = None
        if rec.get("wind"):
            try:
                wind = Decimal(rec["wind"])
            except ArithmeticError:
                wind = None
            if wind is not None and abs(wind) >= 100:
                wind = None
        new.append(ProtocolResult(
            athlete_id=pk, discipline=discipline, result=rec["result"][:20], value=value, wind=wind, date=day,
            competition=(rec.get("comp") or rec.get("file", ""))[:250], event_label=rec.get("header", "")[:150],
            round=key[4], implement=implement_note(rec["code"], sex, birth, day, rec.get("weight", ""),
                                                adult=adult_section(rec.get("header", ""), rec.get("comp", "")),
                                                section=rec.get("header", ""), competition=rec.get("comp", "")),
            place=rec.get("place") if rec.get("place") and rec["place"] < 1000 else None,
            source=rec.get("file", "")[:200]))
        stats["добавлено"] += 1
    if not dry_run:
        with transaction.atomic():
            ProtocolResult.objects.bulk_create(new, batch_size=2000)
    return stats


# --- ЛР и СБ из результатов протоколов ----------------------------------------------------------------------------

def _pick(results, lower: bool):
    """Лучший результат «самого взрослого» снаряда: взрослый выше юношеского, юношеский — по весу, затем свежее."""
    groups: dict[str, list] = {}
    for r in results:
        groups.setdefault(r.implement, []).append(r)
    note = max(groups, key=lambda n: (implement_rank(n), max(r.date for r in groups[n])))
    rows = groups[note]
    return min(rows, key=lambda r: (r.value, r.date)) if lower else min(rows, key=lambda r: (-r.value, r.date))


def _should_replace(old, new, lower: bool) -> bool:
    old_rank, new_rank = implement_rank(old.implement), implement_rank(new.implement)
    if new_rank != old_rank:
        return new_rank > old_rank
    if old.value is None:
        return True
    return new.value < old.value if lower else new.value > old.value


def _fill(best, r) -> None:
    best.result, best.value, best.wind, best.date = r.result, r.value, r.wind, r.date
    best.competition, best.implement, best.source = r.competition[:200], r.implement, ""


@transaction.atomic
def rebuild_bests(athlete_ids=None) -> Counter:
    """ЛР и СБ по результатам протоколов. Попутный ветер больше +2,0 не идёт. Ручной хронометраж (десятые до 600 м)
    в ЛР и СБ не идёт вовсе: ручное и электронное время не сравниваются, а уже записанные ручные ЛР и СБ снимаются.
    Уже записанный ЛР (например, с WA) заменяется, только если новый лучше на том же снаряде или снаряд «взрослее»."""
    stats = Counter()
    qs = ProtocolResult.objects.select_related("discipline").exclude(wind__gt=2).exclude(value=None)
    if athlete_ids is not None:
        qs = qs.filter(athlete_id__in=athlete_ids)
    by_pb, by_sb = {}, {}
    for r in qs.iterator(chunk_size=5000):
        if is_hand_timed(r.discipline, r.result):
            stats["ручной хронометраж: не в ЛР и СБ"] += 1
            continue
        by_pb.setdefault((r.athlete_id, r.discipline_id), []).append(r)
        by_sb.setdefault((r.athlete_id, r.discipline_id, r.date.year), []).append(r)
    for model, groups, key_fields in ((PersonalBest, by_pb, ("athlete_id", "discipline_id")),
                                      (SeasonBest, by_sb, ("athlete_id", "discipline_id", "season"))):
        label = "ЛР" if model is PersonalBest else "СБ"
        hand = model.objects.filter(discipline__group__in=("run", "hurdles"), discipline__distance_m__lte=600)
        if athlete_ids is not None:
            hand = hand.filter(athlete_id__in=athlete_ids)
        hand_ids = [b.pk for b in hand.select_related("discipline") if b.hand_timed]
        if hand_ids:
            model.objects.filter(pk__in=hand_ids).delete()
            stats[f"{label}: снято с ручным временем"] += len(hand_ids)
        athletes = {k[0] for k in groups} | set(athlete_ids or ())
        existing = {tuple(getattr(b, f) for f in key_fields): b
                    for b in model.objects.filter(athlete_id__in=athletes)}
        # ЛР/СБ, посчитанный из протоколов (source пустой), без результата под ним — результат удалён или аннулирован
        stale = [b.pk for key, b in existing.items() if not b.source and key not in groups]
        if stale:
            model.objects.filter(pk__in=stale).delete()
            stats[f"{label}: снято (результата больше нет)"] += len(stale)
        create, update = [], []
        for key, results in groups.items():
            lower = results[0].discipline.lower_is_better
            best = _pick(results, lower)
            old = existing.get(key)
            if old is not None and not old.source and all(r.value != old.value for r in results):
                _fill(old, best)            # прежний лучший результат удалён: берём лучший из оставшихся
                update.append(old)
                stats[f"{label}: пересчитано (прежнего результата нет)"] += 1
            elif old is None:
                new = model(athlete_id=key[0], discipline_id=key[1])
                if model is SeasonBest:
                    new.season = key[2]
                _fill(new, best)
                create.append(new)
                stats[f"{label}: новых"] += 1
            elif _should_replace(old, best, lower):
                _fill(old, best)
                update.append(old)
                stats[f"{label}: улучшено"] += 1
            else:
                stats[f"{label}: остался прежний"] += 1
            if best.implement:
                stats[f"{label}: с невзрослым снарядом"] += 1
        model.objects.bulk_create(create, batch_size=2000)
        model.objects.bulk_update(update, ["result", "value", "wind", "date", "competition", "implement", "source"],
                                  batch_size=2000)
    return stats
