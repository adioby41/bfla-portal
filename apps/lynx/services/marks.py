"""Отметки результата в онлайне: NR (рекорд РБ), MR (рекорд турнира), PB (личный рекорд), SB (лучший в сезоне).

Сравнение со значениями из базы: лучше строго, равный результат не отмечается. Результат с попутным ветром больше
+2,0 в рекорды не идёт. Если у спортсмена нет сохранённого ЛР или СБ, отметка не ставится: мы не знаем, с чем сравнивать."""

from __future__ import annotations

from decimal import Decimal

from apps.athletes.models import PersonalBest, SeasonBest
from apps.athletes.services import records
from apps.entries.models import EntryRow
from apps.protocols.services.results import wind_not_for_records


class Benchmarks:
    def __init__(self, event, athlete_ids):
        self.lower = event.discipline.lower_is_better
        ids = [a for a in set(athlete_ids) if a]
        year = event.competition.start_date.year
        self.pb = {p.athlete_id: p.value for p in PersonalBest.objects.filter(athlete_id__in=ids, discipline=event.discipline)
                   if p.value is not None}
        self.sb = {s.athlete_id: s.value for s in SeasonBest.objects.filter(
            athlete_id__in=ids, discipline=event.discipline, season=year) if s.value is not None}
        by_kg = records.implement_bests(event, ids)
        if by_kg is not None:             # метания: тем же весом снаряда, что на этом виде
            self.pb = {a: b.value for a, b in by_kg[0].items() if b.value is not None}
            self.sb = {a: b.value for a, b in by_kg[1].items() if b.value is not None}
        # ЛР не хуже СБ: ЛР в базе на самом «взрослом» снаряде, а СБ сезона может быть лучше на юношеском
        for a, v in self.sb.items():
            if a in self.pb:
                self.pb[a] = records.pb_or_sb(self.pb[a], v, self.lower)
        record = records.record_for_event(event)
        self.nr = record.value if record is not None and record.value is not None else None
        from apps.protocols.services import meet_records

        meet = meet_records.record_for_event(event)
        self.mr = (meet_records.comparable(meet, event.competition.meet_records.hand_timing_addition)
                   if meet is not None else None)

    def _better(self, value: Decimal, old: Decimal | None) -> bool:
        if old is None:
            return False
        return value < old if self.lower else value > old

    def flags(self, athlete_id: int | None, value: Decimal | None, wind: Decimal | None = None) -> list[str]:
        if value is None or wind_not_for_records(wind):
            return []
        out = []
        if self._better(value, self.nr):
            out.append("NR")
        if self._better(value, self.mr):
            out.append("MR")
        if athlete_id and self._better(value, self.pb.get(athlete_id)):
            out.append("PB")
        elif athlete_id and self._better(value, self.sb.get(athlete_id)):
            out.append("SB")
        return out


def bib_athletes(competition) -> dict[int, int]:
    """Нагрудный номер → спортсмен по заявкам соревнования."""
    return dict(EntryRow.entered(competition).filter(bib__isnull=False).exclude(athlete__status="guest").order_by()
                .values_list("bib", "athlete_id"))
