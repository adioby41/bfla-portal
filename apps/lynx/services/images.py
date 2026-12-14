"""Снимки от Сборщика LIMIT: фотофиниш FinishLynx к забегу, кадр VeriLynx к попытке с заступом.

Сборщик следит за папкой выгрузки Lynx и шлёт каждый новый JPEG отдельным запросом. Куда положить снимок,
решается по имени файла:
  * фотофиниш: «001-1-01.jpg» — вид, круг, забег (как у .lif); допускаются приставки и хвосты вокруг;
  * VeriLynx: «<вид-круг-поток>_<номер>_<попытка>.jpg» (Auto-Export, справка Lynx «EEE-R-HH*ID*Attempt#»),
    разделитель любой не-цифра.

Ответ attached — снимок у забега/попытки (кадр хранится у каждой попытки, удачной и заступа: Дима 14.12, как у eTiming);
skipped — попытка без результата и без заступа (пропуск «-»), кадр не нужен; no_target — забег или попытка ещё не пришли
из Lynx, Сборщик повторит позже.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from django.core.files.base import ContentFile

from apps.accounts.uploads import UploadError, check_image
from apps.competitions.models import Competition

from ..models import LiveAttempt, LiveRun
from . import push

KINDS = ("finish", "field")
EXT = re.compile(r"\.(jpe?g|png)$", re.IGNORECASE)
FINISH_NAME = re.compile(r"(?<!\d)(\d{1,4})-(\d{1,2})-(\d{1,3})(?!\d)")
FIELD_NAME = re.compile(r"(?<!\d)(\d{1,4})-(\d{1,2})-(\d{1,3})\D+(\d{1,5})\D+(\d{1,2})\.(?:jpe?g|png)$", re.IGNORECASE)
# С какого числа VeriLynx считает попытки в имени файла. По справке Lynx неясно (0 или 1): сверить по первой
# настоящей выгрузке и при необходимости поставить 0.
ATTEMPT_BASE = 1


class ImageRefused(Exception):
    """Снимок не принят. retry — Сборщику стоит прислать его позже (данные Lynx ещё не пришли)."""

    def __init__(self, code: str, retry: bool = False) -> None:
        super().__init__(code)
        self.code = code
        self.retry = retry


@dataclass
class Placed:
    status: str      # attached | skipped
    target: str      # «вид 1, круг 1, забег 2» — для журнала Сборщика


def parse_finish(name: str) -> tuple[int, int, int] | None:
    if not EXT.search(name):
        return None
    m = FINISH_NAME.search(name)
    return (int(m.group(1)), int(m.group(2)), int(m.group(3))) if m else None


def parse_field(name: str) -> tuple[int, int, int, int] | None:
    """(вид, круг, номер, попытка) из имени выгрузки VeriLynx."""
    m = FIELD_NAME.search(name)
    if not m:
        return None
    attempt = int(m.group(5)) - ATTEMPT_BASE + 1
    return int(m.group(1)), int(m.group(2)), int(m.group(4)), attempt


def _image(data: bytes, name: str) -> ContentFile:
    f = ContentFile(data, name=name)
    try:
        check_image(f)
    except UploadError as exc:
        raise ImageRefused("bad_image") from exc
    return f


def place(competition: Competition, kind: str, name: str, data: bytes) -> Placed:
    name = re.sub(r"[^A-Za-z0-9._-]", "_", name.rsplit("/", 1)[-1].rsplit("\\", 1)[-1])[:100]
    if kind == "finish":
        key = parse_finish(name)
        if key is None:
            raise ImageRefused("bad_name")
        f = _image(data, name)
        run = LiveRun.objects.filter(competition=competition, event_no=key[0], round=key[1], heat=key[2]).first()
        if run is None:
            raise ImageRefused("no_target", retry=True)
        run.photo.save(name, f, save=True)
        push.notify(competition.pk, {"t": "tables"}, event_no=run.event_no)
        return Placed("attached", f"вид {key[0]}, круг {key[1]}, забег {key[2]}")
    if kind == "field":
        key = parse_field(name)
        if key is None:
            raise ImageRefused("bad_name")
        event_no, round_no, bib, attempt_no = key
        f = _image(data, name)
        attempt = LiveAttempt.objects.filter(competition=competition, event_no=event_no, round=round_no, bib=bib,
                                             attempt=attempt_no, height=0).first()
        target = f"вид {event_no}, №{bib}, попытка {attempt_no}"
        if attempt is None:
            if LiveAttempt.objects.filter(competition=competition, event_no=event_no, round=round_no, bib=bib,
                                          height__gt=0).exists():
                return Placed("skipped", target)      # высота/шест: попытки по высотам, кадры пока не храним
            raise ImageRefused("no_target", retry=True)
        if attempt.mark is None and attempt.kind.upper() != "X":
            return Placed("skipped", target)          # пропуск попытки: снимать нечего
        attempt.photo.save(name, f, save=True)
        push.notify(competition.pk, {"t": "tables"}, event_no=event_no)
        return Placed("attached", target)
    raise ImageRefused("bad_kind")
