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

from ..models import Athlete, PersonalBest, ProtocolResult, SeasonBest

EXCLUDE = re.compile(r"master|ветеран|топаем", re.I)

# --- снаряд в метаниях ---------------------------------------------------------------------------------------------

THROW_NAMES = {"shot-put": "ядро", "discus": "диск", "javelin": "копьё", "hammer": "молот"}
ADULT_KG = {("shot-put", "M"): 7.26, ("shot-put", "F"): 4, ("discus", "M"): 2, ("discus", "F"): 1,
            ("javelin", "M"): 0.8, ("javelin", "F"): 0.6, ("hammer", "M"): 7.26, ("hammer", "F"): 4}
# Нормы WA для юниоров (U20) и юношей (U18); у младших нормы разные, вес не угадываем
AGE_KG = {("shot-put", "M"): {"U18": 5, "U20": 6}, ("discus", "M"): {"U18": 1.5, "U20": 1.75},
          ("javelin", "M"): {"U18": 0.7, "U20": 0.8}, ("hammer", "M"): {"U18": 5, "U20": 6},
          ("shot-put", "F"): {"U18": 3, "U20": 4}, ("discus", "F"): {"U18": 1, "U20": 1},
          ("javelin", "F"): {"U18": 0.5, "U20": 0.6}, ("hammer", "F"): {"U18": 3, "U20": 4}}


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


def implement_note(code: str, sex: str, birth: date, day: date, weight: str = "") -> str:
    """Пометка невзрослого снаряда. Пусто — взрослый снаряд (или это не метание)."""
    if code not in THROW_NAMES or (code, sex) not in ADULT_KG:
        return ""
    adult, name = ADULT_KG[(code, sex)], THROW_NAMES[code]
    kg = _parse_kg(weight)
    if kg is not None and kg <= adult + 0.001:
        return "" if kg >= adult - 0.001 else f"{name} {_kg_text(kg)}"
    group = age_group(birth, day)                 # веса в протоколе нет (или он невозможен): по возрасту
    if not group:
        return ""
    if group in ("U18", "U20"):
        kg = AGE_KG[(code, sex)][group]
        return "" if kg >= adult - 0.001 else f"{name} {_kg_text(kg)} ({group}, по возрасту)"
    return f"детский снаряд ({group})"


def implement_rank(note: str) -> float:
    """Чем больше, тем «взрослее» снаряд: взрослый выше любого, известный вес — по весу, детский без веса ниже."""
    if not note:
        return 100.0
    return _parse_kg(note) or 0.0


def _norm(s: str) -> str:
    return (s or "").lower().replace("ё", "е").strip()


def load(records, *, dry_run: bool = False) -> Counter:
    stats = Counter()
    disciplines = {d.code: d for d in Discipline.objects.all()}
    index: dict[tuple, list[tuple[int, str, date]]] = {}
    for pk, last, first, dob, sex in (Athlete.objects.exclude(status=Athlete.Status.GUEST)
                                      .values_list("pk", "last_name", "first_name", "birth_date", "sex")):
        index.setdefault((_norm(last), _norm(first), dob.isoformat()), []).append((pk, sex, dob))
    existing = set(ProtocolResult.objects.values_list("athlete_id", "discipline_id", "date", "value", "round"))
    new = []
    for rec in records:
        if EXCLUDE.search(rec.get("file", "")):
            stats["ветераны / Топаем-Бегаем"] += 1
            continue
        found = index.get((_norm(rec["last"]), _norm(rec["first"]), rec["dob"]), [])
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
        value = Decimal(str(rec["value"])).quantize(Decimal("0.001"))
        day = date.fromisoformat(rec["date"])
        key = (pk, discipline.pk, day, value, rec.get("round", "")[:20])
        if key in existing:
            stats["уже есть"] += 1
            continue
        existing.add(key)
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
            round=key[4], implement=implement_note(rec["code"], sex, birth, day, rec.get("weight", "")),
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
    """ЛР и СБ по результатам протоколов. Попутный ветер больше +2,0 не идёт. Уже записанный ЛР (например, с WA)
    заменяется, только если новый лучше на том же снаряде или снаряд «взрослее»."""
    stats = Counter()
    qs = ProtocolResult.objects.select_related("discipline").exclude(wind__gt=2)
    if athlete_ids is not None:
        qs = qs.filter(athlete_id__in=athlete_ids)
    by_pb, by_sb = {}, {}
    for r in qs.iterator(chunk_size=5000):
        by_pb.setdefault((r.athlete_id, r.discipline_id), []).append(r)
        by_sb.setdefault((r.athlete_id, r.discipline_id, r.date.year), []).append(r)
    for model, groups, key_fields in ((PersonalBest, by_pb, ("athlete_id", "discipline_id")),
                                      (SeasonBest, by_sb, ("athlete_id", "discipline_id", "season"))):
        athletes = {k[0] for k in groups}
        existing = {tuple(getattr(b, f) for f in key_fields): b
                    for b in model.objects.filter(athlete_id__in=athletes)}
        create, update = [], []
        label = "ЛР" if model is PersonalBest else "СБ"
        for key, results in groups.items():
            lower = results[0].discipline.lower_is_better
            best = _pick(results, lower)
            old = existing.get(key)
            if old is None:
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
