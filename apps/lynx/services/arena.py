"""Справка о спортсменах для LIMIT Арены (представление участников на большом экране).

Архив athletes.zip: athletes.csv (номер;фамилия;имя;вид;PB;SB;команда;фото), photos/<номер>.<ext>
и records.csv (вид;рекорд;кто;подпись) — рекорд РБ по видам: линейка в секторе прыжков в длину.
Одна строка на спортсмена в виде: «вид» — номер вида в Lynx, PB и SB — в этой дисциплине.
Контроллер Арены распаковывает архив в свою папку athletes.
"""

import csv
import io
import zipfile
from pathlib import PurePath

from apps.athletes.models import PersonalBest, SeasonBest
from apps.protocols.services.start_lists import number_events, start_rows

HEADER = ["номер", "фамилия", "имя", "вид", "PB", "SB", "команда", "фото"]
PHOTO_EXT = {".jpg", ".jpeg", ".png", ".webp"}


def _mark(best) -> str:
    if not best:
        return ""
    return f"{best.result}*" if best.wind_assisted else best.result


def arena_rows(competition) -> list[dict]:
    """Строки справки: заявленные с нагрудным номером, по номеру и виду."""
    number_events(competition)
    rows = [r for r in start_rows(competition).select_related("athlete", "event__discipline", "entry")
            if r.bib and r.event.lynx_number and r.relay_team is None]
    athletes = {r.athlete_id for r in rows}
    disciplines = {r.event.discipline_id for r in rows}
    pb = {(b.athlete_id, b.discipline_id): b for b in PersonalBest.objects.filter(
        athlete_id__in=athletes, discipline_id__in=disciplines, implement="")}
    season = competition.start_date.year if competition.start_date else None
    sb = {(b.athlete_id, b.discipline_id): b for b in SeasonBest.objects.filter(
        athlete_id__in=athletes, discipline_id__in=disciplines, season=season, implement="")}
    out = []
    for r in sorted(rows, key=lambda r: (r.bib, r.event.lynx_number)):
        key = (r.athlete_id, r.event.discipline_id)
        photo = r.athlete.photo
        ext = PurePath(photo.name).suffix.lower() if photo else ""
        out.append({
            "номер": r.bib, "фамилия": r.athlete.last_name, "имя": r.athlete.first_name,
            "вид": r.event.lynx_number, "PB": _mark(pb.get(key)), "SB": _mark(sb.get(key)),
            "команда": r.affiliation(competition),
            "фото": f"{r.bib}{ext}" if ext in PHOTO_EXT else "",
            "_photo": photo if ext in PHOTO_EXT else None,
        })
    return out


def arena_records(competition) -> list[dict]:
    """Рекорд РБ (или ВНД по возрасту) для каждого вида соревнования с номером Lynx."""
    from apps.athletes.models import NationalRecord
    from apps.athletes.services.records import CATEGORY_FOR_AGE

    number_events(competition)
    out = []
    for ev in competition.events.select_related("discipline", "age_group").exclude(lynx_number=None):
        category = CATEGORY_FOR_AGE.get(ev.age_group.category) if ev.age_group_id else "RB"
        if category is None:
            continue
        cands = list(NationalRecord.objects.filter(category=category, sex=ev.sex, discipline=ev.discipline)
                     .order_by("variant", "id"))
        # манеж — рекорд шорт-трека, если он есть
        cands.sort(key=lambda r: r.short_track != competition.is_indoor)
        if cands:
            r = cands[0]
            out.append({"вид": ev.lynx_number, "рекорд": r.result.strip(), "кто": r.athletes.strip(),
                        "подпись": "Рекорд РБ" if r.category == "RB" else
                        ("ВНД" if r.category == "VND" else f"ВНД {r.category}")})
    return out


RECORD_HEADER = ["вид", "рекорд", "кто", "подпись"]


def records_csv(rows: list[dict]) -> str:
    buf = io.StringIO()
    writer = csv.writer(buf, delimiter=";", lineterminator="\r\n")
    writer.writerow(RECORD_HEADER)
    for row in rows:
        writer.writerow([row[h] for h in RECORD_HEADER])
    return buf.getvalue()


def arena_csv(rows: list[dict]) -> str:
    buf = io.StringIO()
    writer = csv.writer(buf, delimiter=";", lineterminator="\r\n")
    writer.writerow(HEADER)
    for row in rows:
        writer.writerow([row[h] for h in HEADER])
    return buf.getvalue()


def arena_zip(competition) -> bytes:
    rows = arena_rows(competition)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("athletes.csv", arena_csv(rows).encode("utf-8-sig"))
        z.writestr("records.csv", records_csv(arena_records(competition)).encode("utf-8-sig"))
        done = set()
        for row in rows:
            name = row["фото"]
            if not name or name in done:
                continue
            try:
                with row["_photo"].open("rb") as f:
                    z.writestr(f"photos/{name}", f.read())
                done.add(name)
            except (OSError, ValueError):
                pass                                   # файла нет в хранилище: Арена покажет дорожку
    return buf.getvalue()
