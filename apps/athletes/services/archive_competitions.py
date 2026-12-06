"""Справочник архивных соревнований из результатов протоколов.

Соревнование = файлы протокола с одним названием и пересекающимися датами (PDF и Excel одного старта склеиваются).
Уровень — по названию, «в помещении» — по видам шорт-трека и шапке протокола, город — из шапки (передаётся словарём).
Результаты WA и EA (зарубежные старты из профилей) в справочник не входят."""

from __future__ import annotations

import re
from collections import defaultdict
from datetime import timedelta

from django.db import transaction

from ..models import Athlete, ArchiveCompetition, ProtocolResult
from .wa_points import best_points

INTERNATIONAL = re.compile(r"международн|international|open\b|кубок европ|чемпионат европ|чемпионат мира|первенство мира|"
                           r"первенство европ|олимпийских игр|iaaf|european|world|снг|союзного государства|балтийск", re.I)
NATIONAL = re.compile(r"республик|\bрб\b|беларус|национальн|спартакиада уор|олимпийские дни|универсиад|"
                      r"сусу|кубок рб|кубка рб|чемпионат рб|первенство рб|\bчрб\b|\bпрб\b|national|belarus", re.I)
REGIONAL = re.compile(r"област|\bобл\.|облсовет|брестская|витебская|гомельская|гродненская|минская|могил[её]вская", re.I)
CITY = re.compile(r"(чемпионат|первенство|спартакиада|соревнования)\s+(г\.|города|бреста|минска|гомеля|гродно|витебска|могил[её]ва|"
                  r"бобруйска|барановичей|пинска|мозыря|орши|новополоцка|полоцка|лиды|борисова|молодечно|слонима)|городск|г\.\s?минска\b", re.I)
CITY_FIX = {"Витбеск": "Витебск", "Могилжв": "Могилев", "Лидского": "Лида", "Светлогорска": "Светлогорск",
            "Воложинский": "Воложин", "Гомель Дворец": "Гомель", "Семиборье": "", "Берёза": "Береза"}
SKIP_SOURCES = {"", "WA", "EA"}
PORTAL = "portal:"          # соревнования портала: они и так на портале, в архив не входят


def level_of(name: str, files: str = "") -> str:
    text = f"{name} {files}"
    if INTERNATIONAL.search(name):
        return ArchiveCompetition.Level.INTERNATIONAL
    if NATIONAL.search(name):
        return ArchiveCompetition.Level.NATIONAL
    if REGIONAL.search(text):
        return ArchiveCompetition.Level.REGIONAL
    if CITY.search(name):
        return ArchiveCompetition.Level.CITY
    return ArchiveCompetition.Level.OTHER


def _groups(stats: dict) -> list[list[str]]:
    """Файлы с одним названием и пересекающимися (±1 день) датами — одно соревнование."""
    by_name = defaultdict(list)
    for src, st in stats.items():
        by_name[st["name"]].append(src)
    out = []
    for srcs in by_name.values():
        srcs.sort(key=lambda s: stats[s]["d1"])
        cur = [srcs[0]]
        end = stats[srcs[0]]["d2"]
        for s in srcs[1:]:
            if stats[s]["d1"] <= end + timedelta(days=1):
                cur.append(s)
                end = max(end, stats[s]["d2"])
            else:
                out.append(cur)
                cur, end = [s], stats[s]["d2"]
        out.append(cur)
    return out


@transaction.atomic
def build(headers: dict | None = None) -> dict:
    """headers: {файл: {"city": ..., "indoor": bool}} из шапок протоколов. Возвращает счётчики."""
    headers = headers or {}
    stats: dict[str, dict] = {}
    athletes = Athlete.objects.in_bulk(ProtocolResult.objects.exclude(source__in=SKIP_SOURCES)
                                       .exclude(source__startswith=PORTAL)
                                       .values_list("athlete_id", flat=True).distinct())
    points: dict[str, list] = defaultdict(list)
    for r in (ProtocolResult.objects.exclude(source__in=SKIP_SOURCES).exclude(source__startswith=PORTAL)
              .select_related("discipline")
              .only("athlete_id", "discipline", "result", "value", "wind", "date", "competition", "implement", "source")
              .iterator(chunk_size=20000)):
        st = stats.setdefault(r.source, {"name": r.competition, "d1": r.date, "d2": r.date, "n": 0, "ath": set(), "sh": 0})
        st["d1"], st["d2"] = min(st["d1"], r.date), max(st["d2"], r.date)
        st["n"] += 1
        st["ath"].add(r.athlete_id)
        st["sh"] += r.discipline.short_track or r.discipline.code in ("run-60", "hurdles-60", "combined-5", "combined-7-sh")
        if r.value is not None:
            p = best_points(r, athletes[r.athlete_id])
            if p:
                points[r.source].append(p)
    created = updated = 0
    keep = []
    for group in _groups(stats):
        sts = [stats[s] for s in group]
        name = sts[0]["name"]
        d1, d2 = min(s["d1"] for s in sts), max(s["d2"] for s in sts)
        n = sum(s["n"] for s in sts)
        cities = [CITY_FIX.get(headers.get(s, {}).get("city", ""), headers.get(s, {}).get("city", "")) for s in group]
        city = next((c for c in cities if c), "")
        indoor = (any(headers.get(s, {}).get("indoor") for s in group)
                  or sum(s["sh"] for s in sts) > 0.3 * n or bool(re.search(r"помещени|манеж|зимн|indoor|панорам", name, re.I)))
        top = sorted((p for s in group for p in points[s]), reverse=True)[:10]
        comp = (ArchiveCompetition.objects.filter(name=name, start_date__lte=d2 + timedelta(days=1),
                                                  end_date__gte=d1 - timedelta(days=1)).first())
        auto = {"level": level_of(name, " ".join(group)), "indoor": indoor, "city": city}
        data = {"start_date": d1, "end_date": d2, "sources": "\n".join(sorted(group)), "results": n,
                "athletes": len(set().union(*(s["ath"] for s in sts))), "strength": round(sum(top) / len(top)) if top else None}
        if comp is None:
            comp = ArchiveCompetition.objects.create(name=name, **auto, **data)
            created += 1
        else:
            for k, v in {**data, **({} if comp.edited else auto)}.items():
                setattr(comp, k, v)
            comp.save()
            updated += 1
        keep.append(comp.pk)
        ProtocolResult.objects.filter(source__in=group).update(archive_competition=comp)
    removed = ArchiveCompetition.objects.exclude(pk__in=keep).delete()[0]
    return {"соревнований": len(keep), "новых": created, "обновлено": updated, "удалено": removed}
