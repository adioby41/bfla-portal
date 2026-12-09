"""Медали чемпионатов Беларуси в «Достижения» из результатов протоколов.

Берутся 1–3 места в финале (или в виде без раундов) на чемпионатах РБ: стадион, в помещении, ходьба, многоборья.
Снаряд не взрослый — пропускается. Пересоздаются целиком (source = BLR), поэтому команду можно запускать повторно."""

import re

from django.db import transaction

from ..models import Achievement, ProtocolResult

SOURCE = "BLR"
TITLE = re.compile(r"чемпионат\w*\s+(рб|республики\s+беларусь|беларуси)", re.I)  # зал 2019–2023: «чемпионат Беларуси»
NOT_TITLE = re.compile(r"ветеран|наши надежды|первенств", re.I)
INDOOR = re.compile(r"помещени|панорам", re.I)


def category(competition: str, day, discipline) -> str | None:
    if not TITLE.search(competition or "") or NOT_TITLE.search(competition):
        return None
    indoor = (INDOOR.search(competition) or getattr(discipline, "short_track", False)
              or ("многоборь" in competition.lower() and day.month <= 3))
    return "Чемпионат Беларуси в помещении" if indoor else "Чемпионат Беларуси"


@transaction.atomic
def rebuild_national_titles() -> int:
    Achievement.objects.filter(source=SOURCE).delete()
    best = {}
    rows = (ProtocolResult.objects.filter(place__in=[1, 2, 3], round__in=["", "финал"], implement="")
            .exclude(value=None).filter(competition__iregex=r"чемпионат")
            .exclude(event_label__startswith="[многоб.]")          # вид внутри многоборья — не отдельный титул
            .select_related("discipline").order_by("date"))
    for r in rows.iterator(chunk_size=5000):
        cat = category(r.competition, r.date, r.discipline)
        if not cat:
            continue
        key = (r.athlete_id, r.discipline_id, cat, r.date.year)      # один вид — одна медаль за чемпионат
        if key not in best or r.place < best[key].place:
            best[key] = r
    Achievement.objects.bulk_create([
        Achievement(athlete_id=r.athlete_id, category=cat, competition=r.competition[:200], date=r.date,
                    discipline=r.discipline, discipline_name=r.discipline.name, place=str(r.place),
                    mark=r.result[:20], wind=str(r.wind or ""), source=SOURCE)
        for (_, _, cat, _), r in best.items()], batch_size=2000)
    return len(best)
