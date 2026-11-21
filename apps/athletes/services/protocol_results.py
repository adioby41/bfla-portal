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

from ..models import Athlete, ProtocolResult

EXCLUDE = re.compile(r"master|ветеран|топаем", re.I)


def _norm(s: str) -> str:
    return (s or "").lower().replace("ё", "е").strip()


def load(records, *, dry_run: bool = False) -> Counter:
    stats = Counter()
    disciplines = {d.code: d for d in Discipline.objects.all()}
    index: dict[tuple, list[tuple[int, str]]] = {}
    for pk, last, first, dob, sex in (Athlete.objects.exclude(status=Athlete.Status.GUEST)
                                      .values_list("pk", "last_name", "first_name", "birth_date", "sex")):
        index.setdefault((_norm(last), _norm(first), dob.isoformat()), []).append((pk, sex))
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
        pk, sex = found[0]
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
            round=key[4], place=rec.get("place") if rec.get("place") and rec["place"] < 1000 else None,
            source=rec.get("file", "")[:200]))
        stats["добавлено"] += 1
    if not dry_run:
        with transaction.atomic():
            ProtocolResult.objects.bulk_create(new, batch_size=2000)
    return stats
