"""Метки рекордов у результатов спортсмена: NR (рекорд РБ), NU23R, NU20R, NU18R, NB (высшее национальное достижение).

Результат помечается, если он совпадает с действующим рекордом из таблицы рекордов: тот же вид (зал и стадион —
один вид), то же значение, фамилия спортсмена среди рекордсменов и дата в пределах недели (в протоколе дата вида,
в таблице рекордов — дата старта, они могут расходиться на день-два)."""

from __future__ import annotations

from datetime import timedelta

from ..models import NationalRecord

LABELS = {"RB": "NR", "VND": "NB", "U23": "NU23R", "U20": "NU20R", "U18": "NU18R"}
ORDER = list(LABELS)
DAYS = 7


def _norm(s: str) -> str:
    return (s or "").lower().replace("ё", "е")


def mark_records(athlete, *groups) -> None:
    """Каждому результату из групп ставит атрибут records: список меток (пустой, если не рекорд)."""
    surname = _norm(athlete.last_name)
    records = [r for r in NationalRecord.objects.filter(sex=athlete.sex).exclude(value=None).select_related("discipline")
               if surname and surname in _norm(r.athletes)]
    for items in groups:
        for item in items:
            item.records = []
            if not records or getattr(item, "value", None) is None:
                continue
            base = item.discipline.code.removesuffix("-sh")
            found = set()
            for r in records:
                if r.discipline.code.removesuffix("-sh") != base or r.value != item.value:
                    continue
                if r.date and item.date and abs(r.date - item.date) > timedelta(days=DAYS):
                    continue
                found.add(r.category)
            item.records = [LABELS[c] for c in ORDER if c in found]
