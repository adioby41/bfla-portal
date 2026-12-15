"""Имена документов протоколов и учёт выпусков.

Имя как у World Athletics: AT-HJ-W-f----.SL2..v1
  AT  легкая атлетика, HJ  вид, W  пол (W женщины, M мужчины), f  круг (f финал, h забеги),
  затем четыре поля: возрастная группа, забег, два резервных; SL  стартовый (RS  итоговый),
  2  номер документа, v1  версия шапки."""

import hashlib
import json

from django.utils import timezone

from ..models import Heat, ProtocolIssue

WEEKDAYS = ["понедельник", "вторник", "среда", "четверг", "пятница", "суббота", "воскресенье"]

_FIELD = {"high-jump": "HJ", "pole-vault": "PV", "long-jump": "LJ", "triple-jump": "TJ", "shot-put": "SP",
          "discus": "DT", "javelin": "JT", "hammer": "HT", "relay": "4X",
          "combined-10": "DEC", "combined-9": "ENN", "combined-8": "OCT", "combined-7": "HEP",
          "combined-7-sh": "HEP", "combined-6": "HEX", "combined-5": "PEN", "combined-4": "TET",
          "walk-half-marathon": "HMW", "walk-marathon": "MW"}


def discipline_code(discipline) -> str:
    """HJ, LJ, 100, 110H, 3000SC, 20KW; для шорт-трека в конце SH."""
    code = discipline.code
    sh = "SH" if getattr(discipline, "short_track", False) else ""
    if code in _FIELD:
        return _FIELD[code]
    dist = discipline.distance_m
    if discipline.group == "relay":                       # как у WA: 4X100, 4X400, 4X400MX
        import re

        m = re.search(r"(\d+)x(\d+)", code)
        if m:
            return f"{m[1]}X{m[2]}{'MX' if 'mix' in code else ''}{sh}"
    if dist:
        if discipline.group == "hurdles":
            return f"{dist}H"
        if discipline.group == "steeple":
            return f"{dist}SC"
        if discipline.group == "walk":
            return f"{dist // 1000}KW" if dist % 1000 == 0 else f"{dist}W"
        return f"{dist}{sh}"
    return code.upper().replace("-", "")[:6]


def document_name(event, kind: str, number: int, version: int, heat_letter: str = "") -> str:
    d = event.discipline
    sex = {"F": "W", "X": "X"}.get(event.sex, "M")
    heats = event.heats.all()
    rnd = "f" if all(h.round == Heat.Round.FINAL for h in heats) else "h"
    if kind == ProtocolIssue.Kind.RESULTS and any(h.round == Heat.Round.FINAL for h in heats):
        rnd = "f"                       # итоговый протокол вида с финалом: все круги в одном документе
    age = event.age_group.category if event.age_group.category != "SEN" else ""
    return f"AT-{discipline_code(d)}-{sex}-{rnd}-{age}-{heat_letter}--.{kind}{number}..v{version}"


def _hash(data) -> str:
    return hashlib.sha1(json.dumps(data, ensure_ascii=False, sort_keys=True, default=str).encode()).hexdigest()


def content_key(event, kind: str = "") -> str:
    """Состав забегов; у итогового протокола ещё и результаты: правка результата поднимает номер документа."""
    results = kind == ProtocolIssue.Kind.RESULTS
    parts = []
    if results and event.discipline.group == "combined":
        from ..models import CombinedPart

        parts = list(CombinedPart.objects.filter(heat_entry__heat__event=event).order_by("heat_entry_id", "index")
                     .values_list("heat_entry_id", "index", "code", "result", "status", "status_note", "wind",
                                  "reaction", "points"))
        parts = [[str(x) for x in p] for p in parts]
    return _hash(parts + [[h.round, h.number, h.start_at, [[i.position, i.athlete_id, i.entry_row.bib]
                                                  + ([i.result, i.place, i.status, i.status_note, str(i.wind),
                                                      str(i.reaction), i.attempts, i.rank, i.record, i.meet_record,
                                                      i.jump_off] if results else [])
                                                  for i in h.entries.all()]] for h in event.heats.all()])


def layout_key(competition) -> str:
    return _hash([competition.name, competition.city, competition.start_date, competition.end_date,
                  competition.protocol_logo.name, competition.partners_image.name])


def issue(event, kind: str, user) -> dict:
    """Запись о выпуске: тот же состав и шапка дают тот же номер и время, изменения поднимают номер или версию."""
    content, layout = content_key(event, kind), layout_key(event.competition)
    last = ProtocolIssue.objects.filter(event=event, kind=kind).order_by("-issued_at", "-pk").first()
    if last and last.content_hash == content and last.layout_hash == layout:
        record = last
    else:
        number = (last.number + (last.content_hash != content)) if last else 1
        version = (last.version + (last.layout_hash != layout and last.content_hash == content)) if last else 1
        if last and last.content_hash != content:
            version = 1
        record = ProtocolIssue.objects.create(event=event, kind=kind, number=number, version=version,
                                              content_hash=content, layout_hash=layout, issued_by=user)
    local = timezone.localtime(record.issued_at)
    who = (record.issued_by.get_full_name() or record.issued_by.get_username()) if record.issued_by else ""
    issued = f"{local:%d.%m.%Y} в {local:%H:%M}, {WEEKDAYS[local.weekday()]}"
    stamp = f"Сформирован {issued}"
    if kind == ProtocolIssue.Kind.RESULTS and event.results_official_at:
        # Дима, 15.12.2026: в итоговом — когда утверждён, а не когда собран файл
        approved = timezone.localtime(event.results_official_at)
        when = f"{approved:%d.%m.%Y} в {approved:%H:%M}, {WEEKDAYS[approved.weekday()]}"
        if getattr(event, "review_at", None):
            stamp = f"Пересмотр · сформирован {issued}"
        elif getattr(event, "official_amended", False):
            stamp = f"Утверждён с правками {when}"
        else:
            stamp = f"Утверждён {when}"
    return {
        "name": document_name(event, kind, record.number, record.version),
        "issued": issued,
        "stamp": stamp,
        "by": who,
    }
