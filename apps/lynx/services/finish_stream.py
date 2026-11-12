"""Табло FinishLynx (скрипт ResulTV): кадры «Starts» и «Results» с забегом целиком.

Тело кадра R, поля через <05>: итог («ПРЕДВАРИТЕЛЬНЫЕ» или «ОФИЦИАЛЬНЫЕ») · вид · ветер · номер вида · круг · забег ·
код · старт · число участников · затем по спортсмену 15 полей: место · дорожка · номер · имя · команда · время ·
отставание · … · реакция (11) · …. Каждый кадр несёт весь забег, потерянный пакет исправляет следующий."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from decimal import Decimal

from . import field_stream as fs
from .lif import parse_time

HEADER = 9
WIDTH = 15
# Статусы FinishLynx в русской и английской версии: Не стартовал НС, Фальстарт ФС, Не финишировал НФ,
# Дисквалифицирован ДК, Вычеркнут ВЧ
STATUS_WORDS = {"НС": "DNS", "DNS": "DNS", "ВЧ": "DNS", "SCR": "DNS",
                "НФ": "DNF", "DNF": "DNF",
                "СН": "DQ", "ДСК": "DQ", "ДК": "DQ", "ДИСК": "DQ", "DQ": "DQ", "DSQ": "DQ", "ФС": "DQ", "FS": "DQ"}
# Фальстарт в протоколе это DQ с пунктом правил
STATUS_NOTES = {"ФС": "TR 16.8", "FS": "TR 16.8"}
WIND = re.compile(r"([+-]?\d+[.,]\d)")


@dataclass
class FinishRow:
    place: int | None
    status: str
    lane: int | None
    bib: int | None
    name: str
    team: str
    time: str
    reaction: str
    note: str = ""

    @property
    def seconds(self) -> Decimal | None:
        return parse_time(self.time) if self.time else None


@dataclass
class FinishRun:
    lynx_official: bool
    event_name: str
    wind_text: str
    event_no: int | None
    round: int | None
    heat: int | None
    rows: list[FinishRow] = field(default_factory=list)

    @property
    def wind(self) -> Decimal | None:
        m = WIND.search(self.wind_text or "")
        return Decimal(m.group(1).replace(",", ".")) if m else None

    @property
    def finished(self) -> bool:
        return any(r.time or r.status for r in self.rows)


def parse_run(frame: str) -> FinishRun | None:
    """Кадр без <01> и <04>: «R<02>ПРЕДВАРИТЕЛЬНЫЕ<05>…». Не похожий на забег FinishLynx кадр даёт None."""
    kind, sep, rest = frame.partition(fs.STX)
    if kind != "R" or not sep:
        return None
    f = [x.strip() for x in rest.partition(fs.ETX)[0].split(fs.ENQ)]
    if len(f) < HEADER or not f[3].isdigit() or not re.fullmatch(r"\d+-\d+-\d+", f[6] or ""):
        return None
    run = FinishRun(lynx_official=f[0].upper().startswith("ОФИЦ") or f[0].upper().startswith("OFFICIAL"),
                    event_name=f[1], wind_text=f[2], event_no=int(f[3]), round=fs._int(f[4]), heat=fs._int(f[5]))
    body = f[HEADER:]
    for i in range(0, len(body) - WIDTH + 1, WIDTH):
        c = body[i:i + WIDTH]
        place = int(c[0]) if c[0].isdigit() else None
        code = c[0].upper() if c[0].upper() in STATUS_WORDS else c[5].upper()
        status = STATUS_WORDS.get(code, "")
        run.rows.append(FinishRow(place=place, status=status, lane=fs._int(c[1]), bib=fs._int(c[2]), name=c[3],
                                  team=c[4], time="" if status else c[5], reaction=c[11],
                                  note=STATUS_NOTES.get(code, "") if status else ""))
    return run
