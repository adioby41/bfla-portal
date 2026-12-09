"""Итоговый протокол нового образца (макет v4, утверждён Димой 09.12.2026): данные для шаблона results_pdf.html.

Блоки появляются только когда для них есть данные: очки и «Уч.» при командном зачёте, ветер на стадионе,
реакция в спринте, попытки, сетка высот, рекорды, логотипы, партнёры. Таблица — список колонок (заголовок,
ширина в мм, класс) и строки с ячейками, чтобы забеги и финал были одной формы."""

from dataclasses import dataclass, field
from decimal import Decimal

from django.utils.html import format_html
from django.utils.safestring import mark_safe

MEDAL = {1: "g1", 2: "g2", 3: "g3"}
PAGE_MM = 190                       # ширина листа A4 без полей
PAD_MM = 0                           # ширины колонок в WeasyPrint включают отступы ячейки (box-sizing: border-box)
NAME_MM, TEAM_MM, FIELD_NAME_MM, DOB_MM = 40, 32, 44, 16   # одинаковые во всех таблицах: фамилия и команда стоят на одном месте

LEGEND = [
    ("DNS", "не стартовал"), ("DNF", "не финишировал"), ("DQ", "дисквалифицирован (с пунктом правил)"),
    ("NM", "нет засчитанной попытки"), ("O / X / –", "взятая высота / неудачная попытка / пропуск"),
    ("r", "снялся с соревнований"), ("Q / q", "вышел в следующий круг по месту / по времени или результату"),
    ("*", "ветер больше +2,0 м/с или ручной хронометраж"), ("NR", "рекорд Беларуси"),
]


# ─── имена файлов ──────────────────────────────────────────────────────────────────────────────────────

def file_code(competition) -> str:
    """KARB26 из настроек соревнования, без кода — C и номер соревнования."""
    return (competition.file_code or "").strip().upper() or f"C{competition.pk}"


def event_file_name(competition, doc_name: str) -> str:
    """KARB26_AT-5KW-M-f-U18---.RS1..v1.pdf"""
    return f"{file_code(competition)}_{doc_name}.pdf"


def collection_file_name(competition, kind: str, day: str | None = None) -> str:
    """Сборник: KARB26_AT-ALL.RS.pdf, за день KARB26_AT-DAY1.RS.pdf (номер дня от начала соревнований)."""
    part = "ALL"
    if day:
        from datetime import date

        try:
            part = f"DAY{(date.fromisoformat(day) - competition.start_date).days + 1}"
        except ValueError:
            part = "ALL"
    return f"{file_code(competition)}_AT-{part}.{kind}.pdf"


# ─── шапка вида ────────────────────────────────────────────────────────────────────────────────────────

def _kg_text(kg: float) -> str:
    if kg < 1:
        return f"{round(kg * 1000)} г"
    return f"{kg:g}".replace(".", ",") + " кг"


IMPLEMENT_NAME = {"shot-put": "ядро", "discus": "диск", "javelin": "копьё", "hammer": "молот"}


def implement_badge(event) -> str:
    """Плашка у названия вида, если снаряд не взрослый: «ядро 3 кг», «барьеры 76,2 см»."""
    from apps.athletes.services.protocol_results import ADULT_KG
    from apps.athletes.services.records import event_kg

    code = event.discipline.code.removesuffix("-sh")
    kg = event_kg(event)
    if kg is not None:
        adult = ADULT_KG.get((code, event.sex))
        if adult is not None and abs(kg - adult) > 1e-6:
            return f"{IMPLEMENT_NAME.get(code, 'снаряд')} {_kg_text(kg)}"
        return ""
    if event.discipline.group == "hurdles":
        text = (event.implement or "").strip()
        if not text and event.age_group.category != "SEN":
            text = (event.discipline.implement or "").strip()
        if text:
            return text if "барьер" in text.lower() else f"барьеры {text}"
    return ""


def meet_record_label(competition) -> str:
    return "Рекорд чемпионата" if competition.level == "championship" else "Рекорд турнира"


def records_strip(event, box: list[dict]) -> list[dict]:
    """Полоса рекордов: Рекорд РБ (или ВНД для групп) · рекорд чемпионата/турнира · лидер сезона.
    box — строки records_box + рекорд турнира. Пустые («—») пропускаются."""
    from apps.athletes.services.records import season_label
    from . import meet_records

    season = season_label(event)
    out = []
    for row in box:
        if not row or row.get("result") in (None, "", "—"):
            continue
        label = row["label"]
        if label == season:
            label = "Лидер сезона"
        elif label == meet_records.TITLE:
            label = meet_record_label(event.competition)
        holder = row.get("holder") or ""
        year = (row.get("date") or "")[-4:]
        if year and label != "Лидер сезона":
            holder = f"{holder}, {year}" if holder else year
        out.append({"label": label, "result": row["result"], "holder": holder})
    order = {"Лидер сезона": 2}
    return sorted(out, key=lambda r: order.get(r["label"], 1 if "чемпионата" in r["label"] or "турнира" in r["label"] else 0))


# ─── таблицы ───────────────────────────────────────────────────────────────────────────────────────────

@dataclass
class Col:
    head: str
    width: float | None            # мм; None — гибкая (делят остаток)
    cls: str = ""


@dataclass
class Table:
    cols: list[Col]
    rows: list[dict] = field(default_factory=list)
    kind: str = ""

    def _free(self) -> float:
        fixed = sum(c.width for c in self.cols if c.width)
        return PAGE_MM - fixed - PAD_MM * sum(1 for c in self.cols if "att" not in c.cls and "grid" not in c.cls)

    def widths(self) -> list[float]:
        flex = [c for c in self.cols if not c.width]
        free = self._free()
        return [round(c.width, 2) if c.width else round(max(free, 20) / max(len(flex), 1), 2) for c in self.cols]

    @property
    def filler(self) -> float:
        """Остаток ширины листа в пустую колонку справа: колонки не растягиваются и стоят на одном месте."""
        if any(not c.width for c in self.cols):
            return 0
        return max(round(self._free(), 2), 0)

    @property
    def colgroup(self) -> list[tuple[Col, float]]:
        return list(zip(self.cols, self.widths()))


NO_PLACE_ORDER = {"NM": 1, "DNF": 2, "DQ": 3, "DNS": 4}


def order_key(item):
    """Порядок строк: по местам; без места — сначала выступавшие (NM), затем DNF, DQ, в самом конце DNS."""
    if item.place is not None and not item.status:
        return (0, item.place, 0)
    status = item.status or ("NM" if (item.result or "").startswith("NM") else "")
    return (1, NO_PLACE_ORDER.get(status, 5), item.position or 0)


def participation(item) -> str:
    return {"k": "к", "l": "л"}.get(item.entry_row.participation, "в/к")


def dob(athlete) -> str:
    if athlete is None or athlete.birth_date is None or athlete.birth_date.year <= 1900:
        return ""
    return f"{athlete.birth_date:%d.%m.%Y}"


def result_cell(item, mark: str = "") -> str:
    """Результат слева, отметка Q/q после цифр и не сдвигает их; рекорды — плашки."""
    text = item.result or ""
    if item.status == "DQ" and item.status_note:
        main = format_html('DQ <span class="dim dqn">{}</span>', item.status_note)
    else:
        main = format_html("{}", text)
    tail = mark_safe("")
    if mark:
        tail += format_html('<span class="q">{}</span>', mark)
    if getattr(item, "record", False):
        tail += mark_safe('<span class="mark">NR</span>')
    if getattr(item, "meet_record", False):
        tail += mark_safe('<span class="mark">MR</span>')
    return main + tail


def wind_text(value) -> str:
    if value is None:
        return ""
    value = Decimal(value)
    return f"{value:+.1f}" if value else "0.0"


def _cell(value, cls: str = "") -> dict:
    return {"v": value if value is not None else "", "cls": cls}


def _base_cols(b, *, lane: bool, team_cols: bool, with_rank: bool = True, dob_col: bool = True,
               lane_head: str = "") -> tuple:
    head = [Col("М", 7, "pl")]
    if lane:
        head.append(Col(lane_head or ("Дор" if b["has_lanes"] else "Пор"), 8, "c"))
    head.append(Col("№", 9, "c"))
    head.append(Col("Фамилия, имя", NAME_MM))
    if dob_col:
        head.append(Col("Дата рожд.", DOB_MM))
    head.append(Col("Команда", TEAM_MM))
    tail = []
    if with_rank:
        tail.append(Col("Разр.", 9, "c"))
    if team_cols:
        tail += [Col("Уч.", 7, "c"), Col("Очки", 10, "r")]
    return head, tail


def _person_cells(b, item, *, lane: bool, dob_col: bool = True) -> list[dict]:
    cells = [_cell(item.place if item.place is not None else "", "pl")]
    if lane:
        cells.append(_cell(item.position, "num c"))
    cells.append(_cell(item.entry_row.bib or "", "num c bib"))
    cells.append(_cell(item.athlete.full_name, "nm"))
    if dob_col:
        cells.append(_cell(dob(item.athlete), "num sm"))
    cells.append(_cell(getattr(item, "affiliation", ""), "sm wrap"))
    return cells


def _tail_cells(item, *, with_rank: bool, team_cols: bool) -> list[dict]:
    out = []
    if with_rank:
        out.append(_cell(item.rank, "c"))
    if team_cols:
        out += [_cell(participation(item), "c"), _cell(format_html("<b>{}</b>", item.points) if item.points else "", "num r")]
    return out


def _row_cls(item, extra: str = "", medals: bool = True) -> str:
    """Полоски 1-2-3 только в итоговых местах (финал, сводная таблица), не в забегах и квалификации."""
    return " ".join(p for p in (MEDAL.get(item.place) if medals and not item.status else "", extra) if p)


def track_table(b, items, marks: dict, *, team_cols: bool, show_reaction: bool, medals: bool = True) -> Table:
    """Забег или финал: одна форма таблицы для всех забегов вида."""
    head, tail = _base_cols(b, lane=True, team_cols=team_cols)
    cols = head + [Col("Результат", 22, "l")] + ([Col("Реакция", 13, "r")] if show_reaction else []) + tail
    t = Table(cols, kind="track")
    for item in items:
        cells = _person_cells(b, item, lane=True)
        cells.append(_cell(result_cell(item, marks.get(item.entry_row_id, "")), "res"))
        if show_reaction:
            cells.append(_cell(f"{item.reaction:.3f}" if item.reaction is not None else "", "num r dim"))
        cells += _tail_cells(item, with_rank=True, team_cols=team_cols)
        t.rows.append({"cls": _row_cls(item, medals=medals), "cells": cells})
    return t


def relay_team_name(item) -> str:
    """Команда эстафеты: с составом по этапам — область команды; без состава запись забега и есть команда
    («Могилев МогЦОР»). Графа team в заявке здесь не годится: в ней бывают тренеры."""
    if item.is_relay and item.athlete.region_id:
        return item.athlete.region.name
    return item.athlete.full_name


def relay_table(b, items, *, team_cols: bool, show_reaction: bool, medals: bool = True) -> Table:
    """Эстафета: строка команды, под ней состав в 4 ровные колонки."""
    tail = [Col("Разр.", 9, "c")] + ([Col("Уч.", 7, "c"), Col("Очки", 10, "r")] if team_cols else [])
    cols = ([Col("М", 7, "pl"), Col("Дор" if b["has_lanes"] else "Пор", 8, "c"), Col("Команда · состав по этапам", NAME_MM + DOB_MM + TEAM_MM + 2 * PAD_MM),
             Col("Результат", 22, "l")] + ([Col("Реакция", 13, "r")] if show_reaction else []) + tail)
    t = Table(cols, kind="relay")
    for item in items:
        team = relay_team_name(item)
        cells = [_cell(item.place if item.place is not None else "", "pl"), _cell(item.position, "num c"),
                 _cell(team, "nm"), _cell(result_cell(item), "res")]
        if show_reaction:
            cells.append(_cell(f"{item.reaction:.3f}" if item.reaction is not None else "", "num r dim"))
        cells += _tail_cells(item, with_rank=True, team_cols=team_cols)
        members = [{"name": a.full_name, "year": a.birth_year or ""} for a in item.relay_members]
        t.rows.append({"cls": _row_cls(item, "team", medals=medals), "cells": cells, "members": members, "span": len(cols) - 2})
    return t


def relay_summary(b, overall, *, team_cols: bool) -> Table:
    """Сводный протокол эстафеты по забегам: все команды по местам, забег/дорожка, полоски 1-2-3 только здесь."""
    t = relay_table(b, overall, team_cols=team_cols, show_reaction=False)
    t.cols[1] = Col("", 8, "c")
    t.kind = "relay summary"
    for row in t.rows:
        row["cells"][1] = _cell("", "")              # место «Дор» пустое, колонки как в забегах
    return t


def attempt_cells(item, n: int = 6, wind: bool = True) -> list[dict]:
    """Попытки горизонтальных прыжков и метаний: отметка, под ней ветер; лучшая жирная."""
    attempts = item.attempts if isinstance(item.attempts, list) else []
    best_done = False
    out = []
    for k in range(n):
        a = attempts[k] if k < len(attempts) and isinstance(attempts[k], dict) else {}
        m = (a.get("m") or "").strip()
        w = (a.get("w") or "").strip() if wind else ""
        cls = "att"
        if m.upper() in ("X", "Х"):
            m, w, cls = "X", "", "att x"           # у неудачной попытки ветер не пишем
        elif m in ("-", "–"):
            m = "–"
        elif m and not best_done and item.result and item.result.rstrip("*") == m:
            cls, best_done = "att best", True
        out.append({"m": m, "w": w, "cls": cls})
    return out


def field_table(b, items, marks: dict, *, team_cols: bool, wind: bool, medals: bool = True) -> Table:
    """Горизонтальные прыжки и метания: все попытки, ветер под каждой (на стадионе в прыжках)."""
    n = max([6] + [len(i.attempts) for i in items if isinstance(i.attempts, list)])
    n = min(n, 6)
    shown = any(isinstance(i.attempts, list) and any((a or {}).get("m") for a in i.attempts) for i in items)
    head = [Col("М", 7, "pl"), Col("№", 9, "c"), Col("Фамилия, имя, команда", FIELD_NAME_MM), Col("Дата рожд.", DOB_MM)]
    # как у World Athletics: сначала итоговый результат (ветер под ним), потом попытки; разряд в конце
    mid = [Col("Результат", 14, "l")] + ([] if shown or not wind else [Col("Ветер", 10, "r")])
    att = [Col(str(k + 1), 9.1, "att") for k in range(n)] if shown else []
    tail = [Col("Разр.", 9, "c")] + ([Col("Уч.", 7, "c"), Col("Очки", 10, "r")] if team_cols else [])
    t = Table(head + mid + att + tail, kind="field")
    for item in items:
        name = format_html('{}<span class="team">{}</span>', item.athlete.full_name, getattr(item, "affiliation", ""))
        cells = [_cell(item.place if item.place is not None else "", "pl"), _cell(item.entry_row.bib or "", "num c bib"),
                 _cell(name, "nm"), _cell(dob(item.athlete), "num sm")]
        res = result_cell(item, marks.get(item.entry_row_id, ""))
        if shown and wind and item.wind is not None:
            res = format_html("{}<i>{}</i>", res, wind_text(item.wind))
        cells.append(_cell(res, "res"))
        if not shown and wind:
            cells.append(_cell(wind_text(item.wind), "num r dim"))
        if shown:
            for a in attempt_cells(item, n, wind):
                cells.append(_cell(format_html("{}<i>{}</i>", a["m"], a["w"] or "\u00a0") if wind else a["m"], a["cls"]))
        cells.append(_cell(item.rank, "c"))
        if team_cols:
            cells += [_cell(participation(item), "c"),
                      _cell(format_html("<b>{}</b>", item.points) if item.points else "", "num r")]
        t.rows.append({"cls": _row_cls(item, medals=medals), "cells": cells})
    return t


HEIGHT_COL_MM = 8.2            # одна высота в сетке: «XXO» помещается


def _grid_html(values: list[str], per_line: int, cls: str, col_mm: float = 8.2) -> str:
    """Сетка высот строками по per_line колонок одной ширины: что не влезло — во вторую строку (как у WA)."""
    lines = [values[i:i + per_line] for i in range(0, len(values), per_line)] or [[]]
    out = []
    for line in lines:
        cells = "".join(str(format_html('<td class="{}">{}</td>', cls, v)) for v in line)
        cells += f'<td class="{cls}"></td>' * (per_line - len(line))
        out.append(f"<tr>{cells}</tr>")
    cols = f'<col style="width:{col_mm}mm">' * per_line
    return mark_safe(f'<table class="grid" style="width:{round(per_line * col_mm, 2)}mm"><colgroup>{cols}</colgroup>'
                     + "".join(out) + "</table>")


def height_table(b, items, heights: list[str], jump_off: bool, marks: dict, *, team_cols: bool, medals: bool = True) -> Table:
    """Высота и шест: колонки как в остальных видах (фамилия фиксированной ширины), затем сетка высот;
    не влезающие высоты переносятся второй строкой."""
    values_head = list(heights) + (["ПО"] if jump_off else [])
    head = [Col("М", 7, "pl"), Col("№", 9, "c"), Col("Фамилия, имя, команда", FIELD_NAME_MM), Col("Дата рожд.", DOB_MM),
            Col("Рез.", 13, "l")]
    tail = [Col("Разр.", 9, "c")] + ([Col("Уч.", 7, "c"), Col("Очки", 10, "r")] if team_cols else [])
    grid_mm = PAGE_MM - sum(c.width for c in head + tail) - PAD_MM * (len(head) + len(tail))
    n = max(len(values_head), 1)
    per_line = max(1, int(grid_mm // HEIGHT_COL_MM))
    if n > per_line:                                    # не влезли: две строки поровну (как у WA)
        per_line = -(-n // 2)
    col_mm = round(min(HEIGHT_COL_MM, grid_mm / per_line) - 0.01, 2)
    grid = Col(_grid_html(values_head, per_line, "gh", col_mm), grid_mm, "grid")
    t = Table(head + [grid] + tail, kind="height")
    for item in items:
        name = format_html('{}<span class="team">{}</span>', item.athlete.full_name, getattr(item, "affiliation", ""))
        cells = [_cell(item.place if item.place is not None else "", "pl"), _cell(item.entry_row.bib or "", "num c bib"),
                 _cell(name, "nm"), _cell(dob(item.athlete), "num sm"),
                 _cell(result_cell(item, marks.get(item.entry_row_id, "")), "res")]
        values = list(getattr(item, "hj_cells", []))
        if jump_off:
            values.append(item.jump_off_text if item.jump_off else "")
        cells.append(_cell(_grid_html(values, per_line, "gc", col_mm), "grid"))
        cells.append(_cell(item.rank, "c"))
        if team_cols:
            cells += [_cell(participation(item), "c"),
                      _cell(format_html("<b>{}</b>", item.points) if item.points else "", "num r")]
        t.rows.append({"cls": _row_cls(item, medals=medals), "cells": cells})
    return t


def simple_table(b, items, *, team_cols: bool, head: str = "Результат", medals: bool = True) -> Table:
    """Многоборье (только сумма), шоссе, кросс: место, спортсмен, результат."""
    h, tail = _base_cols(b, lane=False, team_cols=team_cols)
    t = Table(h + [Col(head, 20, "l")] + tail, kind="simple")
    for item in items:
        cells = _person_cells(b, item, lane=False) + [_cell(result_cell(item), "res")]
        cells += _tail_cells(item, with_rank=True, team_cols=team_cols)
        t.rows.append({"cls": _row_cls(item, medals=medals), "cells": cells})
    return t


def summary_table(b, overall, rounds: list[tuple[int, str]], by_round: dict, marks: dict, winds: dict,
                  *, team_cols: bool, wind: bool) -> Table:
    """Сводная таблица бега в несколько кругов (или нескольких забегов): все места, результат каждого круга
    с ветром, разряд, участие, очки. overall — записи в порядке мест (места финала, затем не попавшие)."""
    head, tail = _base_cols(b, lane=True, team_cols=team_cols, lane_head=" ")
    # результат круга, ветер под ним (как в технике): колонки кругов делят оставшуюся ширину
    rest = PAGE_MM - sum(c.width for c in head + tail) - PAD_MM * (len(head) + len(tail) + len(rounds))
    width = round(max(13, min(20, rest / max(len(rounds), 1))) - 0.01, 2)
    mid = [Col(name, width, "l") for _, name in rounds]
    t = Table(head + mid + tail, kind="summary")
    last_final = max((i.place or 0) for i in overall if i.heat.round == 3) if any(i.heat.round == 3 for i in overall) else 0
    for item in overall:
        cells = _person_cells(b, item, lane=True)
        cells[1] = _cell("", "")                       # место «Дор» пустое: колонки как в финале и забегах
        for rnd, _ in rounds:
            src = by_round.get(rnd, {}).get(item.entry_row_id)
            res = result_cell(src, marks.get(rnd, {}).get(item.entry_row_id, "")) if src else ""
            if src and wind and not src.status and src.result_value is not None and winds.get(src.heat_id) is not None:
                res = format_html("{}<i>{}</i>", res, wind_text(winds.get(src.heat_id)))
            cells.append(_cell(res, "res"))
        cells += _tail_cells(item, with_rank=True, team_cols=team_cols)
        cut = "cut" if last_final and item.place == last_final and item.heat.round == 3 else ""
        t.rows.append({"cls": _row_cls(item, cut), "cells": cells})
    return t


# ─── сборник ───────────────────────────────────────────────────────────────────────────────────────────

def participants(blocks, competition) -> list[dict]:
    """Список участников с тренерами по командам. Двойная принадлежность: спортсмен в обеих областях,
    в первой с пометкой «также …», во второй «2-я область, основная …». Эстафеты — по составам."""
    people: dict[int, dict] = {}

    def add(athlete, bib, team, what):
        if athlete is None:
            return
        p = people.setdefault(athlete.pk, {"athlete": athlete, "bib": bib, "team": team, "events": []})
        if what not in p["events"]:
            p["events"].append(what)
        if not p["bib"] and bib:
            p["bib"] = bib

    for b in blocks:
        short = b["event"].short_label
        relay = b["event"].discipline.group == "relay"
        for item in b.get("overall") or []:
            what = f"{short} — {item.place}" if item.place else f"{short} — {item.result or '—'}"
            if relay:
                continue                                 # эстафеты в список участников не вносятся (Дима)
            else:
                add(item.athlete, item.entry_row.bib or "", getattr(item, "affiliation", ""), what)
    teams: dict[str, list] = {}
    on = competition.start_date
    for p in people.values():
        a = p["athlete"]
        team = p["team"] or "Без принадлежности"
        if competition.affiliation_mode == "region" and a.region2_id and a.second_region_active(on) \
                and team == f"{a.region.name}-{a.region2.name}":
            teams.setdefault(a.region.name, []).append({**p, "tag": f"также {a.region2.name}"})
            teams.setdefault(a.region2.name, []).append({**p, "tag": f"2-я область, основная {a.region.name}"})
        else:
            teams.setdefault(team, []).append({**p, "tag": ""})
    out = []
    n = 0
    for team in sorted(teams, key=lambda t: (t == "Без принадлежности", t.replace("г.", ""))):
        rows = []
        for p in sorted(teams[team], key=lambda x: x["athlete"].full_name):
            n += 1
            a = p["athlete"]
            coaches = ", ".join(str(c) for c in a.current_coaches.all()) or ", ".join(str(c) for c in a.coaches.all())
            rows.append({"n": n, "bib": p["bib"], "name": a.full_name, "tag": p["tag"], "dob": dob(a),
                         "coaches": coaches, "events": ", ".join(p["events"])})
        out.append({"team": team, "rows": rows})
    return out


def _countries(athlete_ids) -> int:
    """Стран среди участников: у иностранцев страна в принадлежности, остальные — Беларусь."""
    from apps.accounts.models import Region
    from apps.athletes.models import Athlete

    rows = Athlete.objects.filter(pk__in=athlete_ids).values_list("region__kind", "region__name")
    return len({name if kind == Region.Kind.COUNTRY else "Беларусь" for kind, name in rows})


def tech_stats(blocks) -> list[tuple[str, int]]:
    athletes, teams, medals, records = set(), set(), 0, 0
    for b in blocks:
        items = b.get("overall") or []
        if any(i.place == 1 for i in items):
            medals += 1
        for item in items:
            if b["event"].discipline.group == "relay":
                athletes |= {a.pk for a in item.relay_members}
                continue                                  # команда эстафеты: участники из состава, не «команды»
            athletes.add(item.athlete_id)
            team = getattr(item, "affiliation", "")
            if team:
                teams.add(team.split("-")[0])
            records += 1 if item.record else 0
    countries = _countries(athletes)
    stats = [("Участников", len(athletes))] + ([("Стран", countries)] if countries > 1 else []) + \
        [("Команд", len(teams)), ("Комплектов наград", medals)]
    if records:
        stats.append(("Рекордов РБ", records))
    return stats
