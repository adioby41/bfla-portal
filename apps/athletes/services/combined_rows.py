"""Многоборья в списке результатов карточки: одна строка на старт, виды вложены в неё.

Сумма многоборья — результат с дисциплиной группы «combined» (из профиля WA или из итоговой таблицы протокола).
Виды многоборья — обычные результаты того же соревнования в те же 1–3 дня. Они группируются под суммой, а если
суммы нет, под строкой многоборья без суммы — когда соревнование названо многоборным или набор видов в точности
совпадает с программой многоборья. Сами результаты не меняются: виды по-прежнему идут в ЛР, СБ и аналитику.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date, timedelta

COMBINED_NAME = re.compile(r"многобор|combined|decathlon|heptathlon|pentathlon", re.I)

# код дисциплины без «-sh» -> вид многоборья
PART = {
    "run-60": "60", "run-100": "100", "run-200": "200", "run-400": "400", "run-800": "800", "run-1000": "1000",
    "run-1500": "1500", "hurdles-60": "60H", "hurdles-80": "80H", "hurdles-100": "100H", "hurdles-110": "110H",
    "high-jump": "HJ", "pole-vault": "PV", "long-jump": "LJ", "shot-put": "SP", "discus": "DT", "javelin": "JT",
}

# (код дисциплины суммы, пол, программа). Порядок важен: первая подходящая программа выигрывает.
PROGRAMS = [
    ("combined-10", "M", ["100", "LJ", "SP", "HJ", "400", "110H", "DT", "PV", "JT", "1500"]),
    ("combined-10", "F", ["100", "DT", "PV", "JT", "400", "100H", "LJ", "SP", "HJ", "1500"]),
    ("combined-7", "F", ["100H", "HJ", "SP", "200", "LJ", "JT", "800"]),
    ("combined-7-sh", "M", ["60", "LJ", "SP", "HJ", "60H", "PV", "1000"]),
    ("combined-5", "F", ["60H", "HJ", "SP", "LJ", "800"]),
    ("combined-5", "M", ["60H", "LJ", "SP", "HJ", "1000"]),
    ("combined-5", "M", ["LJ", "JT", "200", "DT", "1500"]),
]
GROUP_DAYS = 3     # многоборье идёт 1–2 дня; виды одного старта не дальше 3 дней друг от друга


@dataclass
class CombinedRow:
    """Строка многоборья. total — результат-сумма (ProtocolResult) или None, если суммы нет."""

    date: date
    competition: str
    name: str
    total: object = None
    parts: list = field(default_factory=list)
    key: str = ""
    is_combined = True

    @property
    def place(self):
        return self.total.place if self.total else None

    @property
    def result(self):
        return self.total.result if self.total else ""


def _part(r) -> str | None:
    return PART.get(r.discipline.code.removesuffix("-sh"))


def _clusters(rows: list) -> list[list]:
    """Результаты одного соревнования, разбитые на старты по датам (разрыв больше GROUP_DAYS — другой старт)."""
    rows = sorted(rows, key=lambda r: r.date)
    out = []
    for r in rows:
        if out and r.date - out[-1][-1].date <= timedelta(days=GROUP_DAYS):
            out[-1].append(r)
        else:
            out.append([r])
    return out


def _program(sex: str, parts: set[str], total_code: str | None):
    for code, s, prog in PROGRAMS:
        if s == sex and (total_code is None or code.removesuffix("-sh") == total_code.removesuffix("-sh")) \
                and parts <= set(prog):
            return code, prog
    return None, None


def group_combined(results: list, sex: str, names: dict[str, str] | None = None) -> list:
    """results — ProtocolResult с discipline, в порядке показа. Возвращает тот же список, где результаты многоборья
    заменены строками CombinedRow (на месте первого из них). names: код многоборья -> название."""
    names = names or {}
    by_comp: dict[str, list] = {}
    for r in results:
        by_comp.setdefault(r.competition.strip().lower(), []).append(r)

    replace: dict[int, CombinedRow] = {}      # id(результата) -> строка, в которую он вошёл
    for rows in by_comp.values():
        for cluster in _clusters(rows):
            totals = [r for r in cluster if r.discipline.group == "combined"]
            events = [r for r in cluster if r.discipline.group != "combined" and _part(r)]
            groups = []
            for t in totals:
                _, prog = _program(sex, set(), t.discipline.code)
                mine = [e for e in events if prog and _part(e) in prog] if len(totals) == 1 else []
                groups.append(CombinedRow(t.date, t.competition, t.discipline.name, t, mine))
            if not totals and events:
                parts = {_part(e) for e in events}
                code, prog = _program(sex, parts, None)
                named = bool(COMBINED_NAME.search(cluster[0].competition))
                if named and len(events) >= 2 or (prog and parts == set(prog)):
                    # название только по полной программе: по части видов многоборье не угадать
                    title = names.get(code, "Многоборье") if prog and parts == set(prog) else "Многоборье"
                    groups.append(CombinedRow(min(e.date for e in events), cluster[0].competition, title, None, events))
            for g in groups:      # виды по дням, внутри дня в порядке протокола (порядок загрузки)
                g.parts.sort(key=lambda e: (e.date, e.pk or 0))
                for r in ([g.total] if g.total else []) + g.parts:
                    replace[id(r)] = g

    out, placed = [], set()
    for r in results:
        g = replace.get(id(r))
        if g is None:
            out.append(r)
        elif id(g) not in placed:
            placed.add(id(g))
            g.key = f"c{len(placed)}"
            out.append(g)
    return out
