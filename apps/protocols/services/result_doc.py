"""Итоговый протокол нового образца (макет v4, утверждён Димой 09.12.2026): данные для шаблона results_pdf.html.

Блоки появляются только когда для них есть данные: очки и «Уч.» при командном зачёте, ветер на стадионе,
реакция в спринте, попытки, сетка высот, рекорды, логотипы, партнёры. Таблица — список колонок (заголовок,
ширина в мм, класс) и строки с ячейками, чтобы забеги и финал были одной формы."""

from dataclasses import dataclass, field
import re
from decimal import Decimal

from django.utils.html import format_html
from django.utils.safestring import mark_safe

MEDAL = {1: "g1", 2: "g2", 3: "g3"}
PAGE_MM = 190                       # ширина листа A4 без полей
PAD_MM = 0                           # ширины колонок в WeasyPrint включают отступы ячейки (box-sizing: border-box)
NAME_MM, FIELD_NAME_MM, DOB_MM = 40, 46, 16   # одинаковые во всех таблицах: фамилия стоит на одном месте

LEGEND = [
    ("DNS", "не стартовал"), ("DNF", "не финишировал"), ("DQ", "дисквалифицирован (с пунктом правил)"),
    ("NM", "нет засчитанной попытки"), ("O / X / –", "взятая высота / неудачная попытка / пропуск"),
    ("r", "снялся с соревнований"), ("Q / q", "вышел в следующий круг по месту / по времени или результату"),
    ("*", "ветер больше +2,0 м/с или ручной хронометраж"),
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


def records_strip(event, box: list[dict], keep_empty: bool = False) -> list[dict]:
    """Полоса рекордов: Рекорд РБ (или ВНД для групп) · рекорд чемпионата/турнира · лидер сезона.
    box — строки records_box + рекорд турнира. Пустые («—») пропускаются."""
    from apps.athletes.services.records import season_label
    from . import meet_records

    season = season_label(event)
    out = []
    for row in box:
        if not row or (not keep_empty and row.get("result") in (None, "", "—")):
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
        result = str(row["result"] or "—")
        if THOUSANDTHS.match(result):                       # лидер сезона с тысячными — до сотых
            result = hundredths_text(result).split(" (")[0]
        out.append({"label": label, "result": result, "holder": holder})
    order = {"Лидер сезона": 2}
    return sorted(out, key=lambda r: order.get(r["label"], 1 if "чемпионата" in r["label"] or "турнира" in r["label"] else 0))


# ─── порядок видов в сборнике ──────────────────────────────────────────────────────────────────────────
# Дима, 10.12.2026: спринт, средние, выносливость, барьеры, препятствия, ходьба, эстафеты, длина, тройной,
# высота, шест, ядро, молот, копьё, диск, многоборье.

FIELD_ORDER = {"long-jump": 7, "triple-jump": 8, "high-jump": 9, "pole-vault": 10, "shot-put": 11, "hammer": 12,
               "javelin": 13, "javelin-old": 13, "discus": 14}
GROUP_ORDER = {"hurdles": 3, "steeple": 4, "walk": 5, "relay": 6, "combined": 15}
SEX_ORDER = {"M": 0, "F": 1, "X": 2}
AGE_ORDER = {"SEN": 0, "U23": 1, "U20": 2, "U18": 3, "U16": 4, "U14": 5}


def event_order_key(event) -> tuple:
    d = event.discipline
    distance = d.distance_m or 0
    if d.code in FIELD_ORDER:
        rank = FIELD_ORDER[d.code]
    elif d.group == "run":
        rank = 0 if distance <= 400 else 1 if distance <= 1609 else 2       # спринт, средние, выносливость
    else:
        rank = GROUP_ORDER.get(d.group, 16)
    if d.group == "combined":
        distance = int("".join(ch for ch in d.code if ch.isdigit()) or 0)
    age = getattr(getattr(event, "age_group", None), "category", "") or ""
    return (rank, distance, SEX_ORDER.get(event.sex, 3), AGE_ORDER.get(age, 6),
            event.start_at.timestamp() if event.start_at else 0, event.pk)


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
    boxed: bool = False           # серия попыток в рамке (box_attempts)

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
    if not item.status and getattr(item, "result_value", None) is not None and _vk(item):
        # вне конкурса с результатом: после всех мест, между собой по результату
        better_low = _lower_is_better(item)
        value = item.result_value if better_low else -item.result_value
        return (0, float("inf"), value)
    status = item.status or ("NM" if (item.result or "").startswith("NM") else "")
    return (1, NO_PLACE_ORDER.get(status, 5), item.position or 0)


def _vk(item) -> bool:
    row = getattr(item, "entry_row", None)
    return hasattr(row, "scoring_part") and row.scoring_part() == row.Participation.OUT_OF_COMPETITION


def _lower_is_better(item) -> bool:
    """Бег, ходьба, эстафеты: меньше лучше; прыжки, метания и сумма многоборья: больше лучше."""
    try:
        return item.heat.event.discipline.group not in ("jump_h", "jump_v", "throw", "combined")
    except AttributeError:
        return True


def place_text(item):
    """Ячейка места: число, «в/к» у выступавшего вне конкурса, иначе пусто."""
    if item.place is not None:
        return item.place
    if not item.status and _vk(item) and (item.result or "").strip() and not item.result.startswith("NM"):
        return "в/к"
    return ""


def participation(item) -> str:
    return item.entry_row.part_label


def dob(athlete) -> str:
    if athlete is None or athlete.birth_date is None or athlete.birth_date.year <= 1900:
        return ""
    return f"{athlete.birth_date:%d.%m.%Y}"


def record_mark(event) -> str:
    """Отметка рекорда по возрасту вида: NR у взрослых, NRU20 / NRU18 у молодёжи и юношей (U16 бьёт рекорд U18)."""
    from apps.athletes.services.records import CATEGORY_FOR_AGE

    age = getattr(event, "age_group", None)
    category = CATEGORY_FOR_AGE.get(getattr(age, "category", "") or "", "RB")
    return "NR" if category == "RB" else f"NR{category}"


def record_legend(mark: str) -> str:
    return "рекорд Беларуси" if mark == "NR" else f"рекорд Беларуси {mark[2:]}"


THOUSANDTHS = re.compile(r"^(?P<head>(?:\d+:)*\d+)\.(?P<frac>\d{3})(?P<tail>\**)$")


def hundredths_text(text: str) -> str:
    """Время с тысячными в протоколе — сотые (округление вверх), тысячные в скобках: «7.873» → «7.88 (.873)»."""
    m = THOUSANDTHS.match(text or "")
    if not m:
        return text
    frac = int(m["frac"])
    up = -(-frac // 10)                                   # вверх до сотых
    head = m["head"]
    if up == 100:                                         # 7.995 → 8.00
        parts = head.split(":")
        seconds = int(parts[-1]) + 1
        if len(parts) > 1 and seconds == 60:
            parts[-1], parts[-2] = "00", str(int(parts[-2]) + 1)
        else:
            parts[-1] = str(seconds).zfill(len(parts[-1]))
        head, up = ":".join(parts), 0
    return f"{head}.{up:02d}{m['tail']} (.{m['frac']})"


def status_note_text(status: str, note: str) -> str:
    """Примечание к статусу: у DQ пункт правил «TR16.8», у DNF/DNS/NM в скобках «(спр)» — снят по справке врача."""
    note = (note or "").strip()
    if not note or not status:
        return ""
    if status == "DQ":
        return note
    return note if note.startswith("(") else f"({note})"


def result_cell(item, mark: str = "", nr: str = "NR") -> str:
    """Результат слева, отметка Q/q после цифр и не сдвигает их; рекорды — плашки.
    DQ с пунктом правил: «DQ TR16.8»."""
    text = item.result or ""
    if item.status and item.status_note:
        main = format_html('{} <span class="dqn">{}</span>', item.status, status_note_text(item.status, item.status_note))
    elif getattr(item, "thousandths", False):
        m = THOUSANDTHS.match(text)
        main = format_html('{}<span class="th"> (.{})</span>', hundredths_text(text).split(" (")[0], m["frac"]) if m \
            else format_html("{}", text)
    else:
        main = format_html("{}", text)
    tail = mark_safe("")
    if mark:
        tail += format_html('<span class="q">{}</span>', mark)
    if getattr(item, "record", False):
        tail += format_html('<span class="mark">{}</span>', nr)
    if getattr(item, "meet_record", False):
        tail += mark_safe('<span class="mark">MR</span>')
    return main + tail + card_mark(item)


CARD_LEGEND = [("YC", "жёлтая карточка (предупреждение)"), ("YRC", "вторая жёлтая и красная карточка"),
               ("RC", "красная карточка (отстранение)")]


def card_mark(item):
    """Карточка после результата: «YC TR16.5» (TR7.1). В эстафете карточки участников идут команде."""
    card = getattr(item, "card", "")
    if not card:
        return mark_safe("")
    rule = getattr(item, "card_rule", "")
    return format_html('<span class="crd {}">{}</span>{}', card.lower(), card,
                       format_html('<span class="dqn"> {}</span>', rule) if rule else "")


def name_with_card(name, card: str):
    """Фамилия в стартовом следующих видов с отметкой полученной жёлтой карточки."""
    if not card:
        return name
    return format_html('{}<span class="crd {}">{}</span>', name, card.lower(), card)


def wind_text(value) -> str:
    if value is None:
        return ""
    value = Decimal(value)
    return f"{value:+.1f}" if value else "0.0"


def box_attempts(t) -> None:
    """Попытки в рамке, как в протоколах EA (Дима, 11.12.2026): клетки попыток (сетки высот, видов многоборья)
    одной строки обводятся общей рамкой, чтобы серия не путалась с соседними колонками."""
    if t is None:
        return
    boxed = False
    for row in t.rows:
        cells = row.get("cells") or []
        idx = [n for n, c in enumerate(cells)
               if any(k in (c.get("cls") or "").split() for k in ("att", "grid")) or
               ("mb" in (c.get("cls") or "").split() and "lbl" not in (c.get("cls") or "").split())]
        if not idx:
            continue
        for n in idx:
            cells[n]["cls"] = (cells[n].get("cls") or "") + " bx"
        cells[idx[0]]["cls"] += " a1"
        cells[idx[-1]]["cls"] += " aN"
        boxed = True
    t.boxed = boxed


def _cell(value, cls: str = "") -> dict:
    return {"v": value if value is not None else "", "cls": cls}


# ─── одна сетка колонок на вид ─────────────────────────────────────────────────────────────────────────
# Сводная, финал и забеги одного вида собираются из одних колонок одной ширины: разряд, участие и очки
# всегда стоят в одном месте. Команда (спортшкола) забирает остаток ширины листа и пишется узким шрифтом
# в две строки, если не влезает в одну.

PL_MM, LANE_MM, BIB_MM, RANK_MM, PART_MM, PTS_MM, REACT_MM, RES_MM = 7, 8, 9, 11, 7, 10, 13, 22   # «МСМК» влезает
REGION_MM = 22                        # «Гродненская» узким шрифтом
ROUND_MM = 15.5                       # колонка круга в сводной: результат и ветер под ним


@dataclass
class Grid:
    team: bool = False                # колонки «Уч.» и «Очки» (командный зачёт)
    reaction: bool = False
    rounds: int = 0                   # кругов в сводной таблице
    nr: str = "NR"
    region: bool = False              # спартакиада ДЮСШ: колонка «Область» после «Команда»

    @property
    def mid(self) -> float:
        """Блок результата: «Результат» + «Реакция» в забегах, колонки кругов в сводной."""
        return round(max(RES_MM + (REACT_MM if self.reaction else 0), ROUND_MM * self.rounds), 2)


def _tail_cols(grid: Grid) -> list:
    return [Col("Разр.", RANK_MM, "c")] + ([Col("Уч.", PART_MM, "c"), Col("Очки", PTS_MM, "r")] if grid.team else [])


def _base_cols(b, grid: Grid, *, lane: bool, dob_col: bool = True, lane_head: str = "") -> tuple:
    head = [Col("М", PL_MM, "pl")]
    if lane:
        head.append(Col(lane_head or ("Дор" if b["has_lanes"] else "Пор"), LANE_MM, "c"))
    head.append(Col("№", BIB_MM, "c"))
    head.append(Col("Фамилия, имя", NAME_MM))
    if dob_col:
        head.append(Col("Дата рожд.", DOB_MM))
    head.append(Col("Команда", None))                # остаток листа: колонки справа стоят на одном месте
    if grid.region:
        head.append(Col("Область", REGION_MM))
    return head, _tail_cols(grid)


def team_cell(text: str) -> dict:
    """Команда узким шрифтом, при нехватке места — в две строки; очень длинная — мельче."""
    text = text or ""
    return _cell(text, "tm xs" if len(text) > 70 else "tm")


def name_cls(name: str, room: float = NAME_MM) -> str:
    """Длинная фамилия с именем сжимается узким шрифтом, а не обрезается."""
    return "nm cond" if len(name) * 1.75 > room else "nm"


def _person_cells(b, item, *, lane: bool, dob_col: bool = True, grid: Grid | None = None) -> list[dict]:
    cells = [_cell(place_text(item), "pl")]
    if lane:
        cells.append(_cell(item.position, "num c"))
    cells.append(_cell(item.entry_row.bib or "", "num c bib"))
    name = item.athlete.full_name
    cells.append(_cell(name, name_cls(name)))
    if dob_col:
        cells.append(_cell(dob(item.athlete), "num sm"))
    cells.append(team_cell(getattr(item, "affiliation", "")))
    if grid is not None and grid.region:
        cells.append(_cell(getattr(item, "region_text", ""), "tm"))
    return cells


def _tail_cells(item, grid: Grid, *, points: bool) -> list[dict]:
    out = [_cell(item.rank, "c")]
    if grid.team:
        pts = format_html("<b>{}</b>", item.points) if points and getattr(item, "points", None) else ""
        out += [_cell(participation(item), "c"), _cell(pts, "num r")]
    return out


def _row_cls(item, extra: str = "", medals: bool = True) -> str:
    """Полоски 1-2-3 только в итоговых местах (финал, сводная таблица), не в забегах и квалификации."""
    return " ".join(p for p in (MEDAL.get(item.place) if medals and not item.status else "", extra) if p)


def _mid_cols(grid: Grid) -> list:
    if grid.reaction:
        return [Col("Результат", grid.mid - REACT_MM, "l"), Col("Реакция", REACT_MM, "r")]
    return [Col("Результат", grid.mid, "l")]


def _mid_cells(item, grid: Grid, mark: str) -> list:
    cells = [_cell(result_cell(item, mark, grid.nr), "res")]
    if grid.reaction:
        cells.append(_cell(f"{item.reaction:.3f}" if item.reaction is not None else "", "num r dim"))
    return cells


def track_table(b, items, marks: dict, *, grid: Grid, points: bool = True, medals: bool = True) -> Table:
    """Забег или финал: одна форма таблицы для всех забегов вида и сводной."""
    head, tail = _base_cols(b, grid, lane=True)
    t = Table(head + _mid_cols(grid) + tail, kind="track")
    for item in items:
        cells = _person_cells(b, item, lane=True, grid=grid) + _mid_cells(item, grid, marks.get(item.entry_row_id, ""))
        cells += _tail_cells(item, grid, points=points)
        t.rows.append({"cls": _row_cls(item, medals=medals), "cells": cells})
    return t


def relay_team_name(item) -> str:
    """Команда эстафеты: с составом по этапам — область команды; без состава запись забега и есть команда
    («Могилев МогЦОР»). Графа team в заявке здесь не годится: в ней бывают тренеры."""
    if getattr(item, "region_text", None) is not None and item.is_relay:
        return getattr(item, "affiliation", "") or item.athlete.full_name   # спартакиада: команда-школа
    if item.is_relay and item.athlete.region_id:
        from apps.entries.models import EntryRow

        name = item.athlete.region.name
        row = item.entry_row
        several = row.relay_team and EntryRow.objects.filter(
            entry_id=row.entry_id, event_id=row.event_id, relay_leg__isnull=False).exclude(relay_team=row.relay_team).exists()
        return f"{name} {row.relay_team}" if several else name      # две команды области: «Гомельская 1», «Гомельская 2»
    return item.athlete.full_name


def relay_members(item) -> list[dict]:
    """Состав по этапам; у эстафеты без заявок (одна запись на команду) фамилии берутся из графы команды
    стартового списка, если там перечислены участники («Белоусов, Заулицкий, Воложанин, Сидорович»)."""
    if item.is_relay:
        from apps.entries.models import EntryRow

        rows = EntryRow.objects.filter(entry_id=item.entry_row.entry_id, event_id=item.entry_row.event_id,
                                       relay_team=item.entry_row.relay_team,
                                       relay_leg__isnull=False).select_related("athlete").order_by("relay_leg")
        return [_member(r.athlete, r.bib) for r in rows]
    text = getattr(item, "affiliation", "") or ""
    names = [n.strip() for n in text.split(",") if n.strip()]
    if len(names) >= 3 and all(len(n) <= 40 for n in names):
        return [_member_by_surname(item, n) for n in names]
    return []


def _member_by_surname(item, surname: str) -> dict:
    """Фамилия из стартового списка эстафеты → фамилия и имя спортсмена, если он один такой среди
    участников соревнования (тёзки — оставляем фамилию как есть)."""
    from apps.protocols.models import HeatEntry

    if " " in surname:
        return {"name": surname, "bib": "", "dob": ""}
    found = {}
    for h in HeatEntry.objects.filter(heat__event__competition_id=item.heat.event.competition_id,
                                      athlete__last_name__iexact=surname, athlete__first_name__gt="",
                                      ).select_related("athlete", "entry_row")[:10]:
        found.setdefault(h.athlete_id, (h.athlete, h.entry_row.bib))
    if len(found) == 1:
        athlete, bib = next(iter(found.values()))
        return _member(athlete, bib)
    return {"name": surname, "bib": "", "dob": ""}


def _member(athlete, bib) -> dict:
    return {"name": athlete.full_name, "bib": bib or "", "dob": dob(athlete)}


def relay_lane_head(b) -> str:
    """Эстафеты до 4×400 (и смешанные) бегут по дорожкам: «Дор»; 4×800 и длиннее — «Пор»."""
    if b.get("has_lanes"):
        return "Дор"
    distance = getattr(getattr(b.get("event"), "discipline", None), "distance_m", None)
    return "Дор" if distance and distance <= 1600 else "Пор"


def relay_table(b, items, *, grid: Grid, points: bool = True, medals: bool = True, members: bool = True) -> Table:
    """Эстафета: строка команды, под ней состав в 4 ровные колонки (в сводной состав не пишем)."""
    cols = [Col("М", PL_MM, "pl"), Col(relay_lane_head(b), LANE_MM, "c"),
            Col("Команда" + (" · состав по этапам" if members else ""), None)]
    cols += ([Col("Область", REGION_MM)] if grid.region else []) + _mid_cols(grid) + _tail_cols(grid)
    t = Table(cols, kind="relay")
    for item in items:
        team = relay_team_name(item)
        cells = [_cell(place_text(item), "pl"), _cell(item.position, "num c"),
                 _cell(team, name_cls(team, 60))]
        cells += [_cell(getattr(item, "region_text", ""), "tm")] if grid.region else []
        cells += _mid_cells(item, grid, "")
        cells += _tail_cells(item, grid, points=points)
        people = relay_members(item) if members else []
        t.rows.append({"cls": _row_cls(item, "team" if people else "", medals=medals), "cells": cells,
                       "members": people, "span": len(cols) - 2})
    return t


def relay_summary(b, overall, *, grid: Grid) -> Table:
    """Сводный протокол эстафеты по забегам: все команды по местам, без состава; полоски 1-2-3 только здесь."""
    no_react = Grid(team=grid.team, reaction=False, rounds=grid.rounds, nr=grid.nr, region=grid.region)
    t = relay_table(b, overall, grid=no_react, members=False)
    if grid.reaction:                                  # ширина блока результата как в забегах
        t.cols[3] = Col("Результат", grid.mid, "l")
    t.cols[1] = Col("", LANE_MM, "c")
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
            m, cls = "X", "att x"                 # ветер при заступе тоже пишем (Дима 11.12.2026)
        elif m in ("-", "–"):
            m = "–"
        elif m and not best_done and item.result and item.result.rstrip("*") == m:
            cls, best_done = "att best", True
        out.append({"m": m, "w": w, "cls": cls})
    return out


def attempts_shown(items) -> bool:
    return any(isinstance(i.attempts, list) and any((a or {}).get("m") for a in i.attempts if isinstance(a, dict))
               for i in items)


def _name_team(item, room: float) -> str:
    name, team = item.athlete.full_name, getattr(item, "affiliation", "") or ""
    if getattr(item, "region_text", ""):
        team = f"{team} · {item.region_text}" if team else item.region_text   # в технике команда под фамилией
    ncls = ' class="cond"' if len(name) * 1.75 > room else ""
    return format_html('<span{}>{}</span><span class="team">{}</span>', mark_safe(ncls), name, team)


ATT_MM, FIELD_RES_MM, ORDER_MM = 9.1, 14, 7


def field_table(b, items, marks: dict, *, grid: Grid, wind: bool, shown: bool, points: bool = True,
                medals: bool = True) -> Table:
    """Горизонтальные прыжки и метания: все попытки, ветер под каждой (на стадионе в прыжках).
    Квалификация и финал — одни колонки: фамилия с командой забирает остаток ширины."""
    n = 6
    head = [Col("М", PL_MM, "pl"), Col("Пор", ORDER_MM, "c"), Col("№", BIB_MM, "c"), Col("Фамилия, имя, команда", None),
            Col("Дата рожд.", DOB_MM)]
    # как у World Athletics: сначала итоговый результат (ветер под ним), потом попытки; разряд в конце
    mid = [Col("Результат", FIELD_RES_MM, "l")] + ([] if shown or not wind else [Col("Ветер", 10, "r")])
    att = [Col(str(k + 1), ATT_MM, "att") for k in range(n)] if shown else []
    t = Table(head + mid + att + _tail_cols(grid), kind="field")
    room = t.widths()[3]
    for item in items:
        cells = [_cell(place_text(item), "pl"), _cell(item.position, "num c dim"),
                 _cell(item.entry_row.bib or "", "num c bib"), _cell(_name_team(item, room), "nm"),
                 _cell(dob(item.athlete), "num sm")]
        res = result_cell(item, marks.get(item.entry_row_id, ""), grid.nr)
        if shown and wind and item.wind is not None:
            res = format_html("{}<i>{}</i>", res, wind_text(item.wind))
        cells.append(_cell(res, "res"))
        if not shown and wind:
            cells.append(_cell(wind_text(item.wind), "num r dim"))
        if shown:
            for a in attempt_cells(item, n, wind):
                cells.append(_cell(format_html("{}<i>{}</i>", a["m"], a["w"] or " ") if wind else a["m"], a["cls"]))
        cells += _tail_cells(item, grid, points=points)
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
    two = " two" if len(lines) > 1 else ""            # высоты в 2 строки: сетка линий, чтобы было видно что к чему
    return mark_safe(f'<table class="grid{two}" style="width:{round(per_line * col_mm, 2)}mm"><colgroup>{cols}</colgroup>'
                     + "".join(out) + "</table>")


def height_table(b, items, heights: list[str], jump_off: bool, marks: dict, *, grid: Grid, points: bool = True,
                 medals: bool = True) -> Table:
    """Высота и шест: колонки как в остальных видах (фамилия фиксированной ширины), затем сетка высот;
    не влезающие высоты переносятся второй строкой."""
    values_head = list(heights) + (["ПО"] if jump_off else [])
    head = [Col("М", PL_MM, "pl"), Col("Пор", ORDER_MM, "c"), Col("№", BIB_MM, "c"),
            Col("Фамилия, имя, команда", FIELD_NAME_MM),
            Col("Дата рожд.", DOB_MM), Col("Рез.", 13, "l")]
    tail = _tail_cols(grid)
    grid_mm = round(PAGE_MM - sum(c.width for c in head + tail), 2)
    n = max(len(values_head), 1)
    per_line = max(1, int(grid_mm // HEIGHT_COL_MM))
    if n > per_line:                                    # не влезли: две строки поровну (как у WA)
        per_line = -(-n // 2)
    col_mm = round(min(HEIGHT_COL_MM, grid_mm / per_line) - 0.01, 2)
    gcol = Col(_grid_html(values_head, per_line, "gh", col_mm), grid_mm, "grid")
    t = Table(head + [gcol] + tail, kind="height")
    for item in items:
        cells = [_cell(place_text(item), "pl"), _cell(item.position, "num c dim"),
                 _cell(item.entry_row.bib or "", "num c bib"), _cell(_name_team(item, FIELD_NAME_MM), "nm"), _cell(dob(item.athlete), "num sm"),
                 _cell(result_cell(item, marks.get(item.entry_row_id, ""), grid.nr), "res")]
        values = list(getattr(item, "hj_cells", []))
        if jump_off:
            values.append(item.jump_off_text if item.jump_off else "")
        values += [""] * (n - len(values))
        cells.append(_cell(_grid_html(values, per_line, "gc", col_mm), "grid"))
        cells += _tail_cells(item, grid, points=points)
        t.rows.append({"cls": _row_cls(item, medals=medals), "cells": cells})
    return t


def simple_table(b, items, *, grid: Grid, head: str = "Результат", points: bool = True, medals: bool = True) -> Table:
    """Многоборье (только сумма), шоссе, кросс: место, спортсмен, результат."""
    h, tail = _base_cols(b, grid, lane=False)
    t = Table(h + [Col(head, RES_MM, "l")] + tail, kind="simple")
    for item in items:
        cells = _person_cells(b, item, lane=False, grid=grid) + [_cell(result_cell(item, "", grid.nr), "res")]
        cells += _tail_cells(item, grid, points=points)
        t.rows.append({"cls": _row_cls(item, medals=medals), "cells": cells})
    return t


# ─── многоборье по видам (макет v4) ────────────────────────────────────────────────────────────────────
# Блок на спортсмена: в каждом виде результат, ветер, очки WA, сумма после вида и место по сумме в скобках.

CB_NAME_MM, CB_LBL_MM, CB_SUM_MM, CB_RANK_MM = 34, 8, 13, 11


def _ordinal_gone(by: dict) -> str:
    done = [i for i, p in by.items() if p.status != "DNS" and (p.status or p.result_value is not None)]
    return f"снялся после {max(done)}-го вида" if done else ""


def combined_cell(part, wind: bool, wind_line: bool = True):
    """Клетка вида в итоге многоборья. wind_line=False — строки «ветер» нет совсем (манеж, виды без ветра)."""
    if part is None:
        return ""
    res = part.result or ""
    if part.status == "DQ":
        res = "DQ"
    w = wind_text(part.wind) if wind and part.wind is not None and not part.status else ""
    pts = "" if part.points is None else str(part.points)
    total = format_html("{}<small> ({})</small>", part.total, part.place) if part.total is not None and part.place \
        else (str(part.total) if part.total is not None else mark_safe("&nbsp;"))
    if not wind_line:
        return format_html("<b>{}</b><span>{}</span><em>{}</em>", res, pts or mark_safe("&nbsp;"), total)
    return format_html("<b>{}</b><i>{}</i><span>{}</span><em>{}</em>", res, w or mark_safe("&nbsp;"),
                       pts or mark_safe("&nbsp;"), total)


def combined_table(b, items, codes: list[str], names: list[str], parts: dict, *, grid: Grid, indoor: bool,
                   wind_codes: set) -> Table:
    """Итог многоборья: строка на спортсмена, колонки видов одной ширины, сумма с отставанием от лидера."""
    n = max(len(codes), 1)
    many = n >= 9                     # десятиборье: без колонки подписей, цифры мельче, фамилия уже
    name_mm = CB_NAME_MM - (6 if many else 0)
    tail = _tail_cols(grid)
    tail[0] = Col("Разр.", CB_RANK_MM, "c")          # «МСМК» целиком
    fixed = PL_MM + BIB_MM + name_mm + (0 if many else CB_LBL_MM) + CB_SUM_MM + sum(c.width for c in tail)
    part_mm = round((PAGE_MM - fixed) / n - 0.005, 2)
    cls = "mb sm10" if many else "mb"
    cols = [Col("М", PL_MM, "pl"), Col("№", BIB_MM, "c"), Col("Фамилия, имя", name_mm)]
    cols += [] if many else [Col("", CB_LBL_MM, "mb lbl")]
    cols += [Col(name, part_mm, cls) for name in names]
    cols += [Col("Сумма", CB_SUM_MM, "l")] + tail
    t = Table(cols, kind="combined")
    leader = max((i.result_value for i in items if i.place == 1 and i.result_value is not None), default=None)
    wind_line = bool(wind_codes)
    label = mark_safe("<b>рез.</b><i>ветер</i><span>очки</span><em>сумма</em>" if wind_line else
                      "<b>рез.</b><span>очки</span><em>сумма</em>")
    for item in items:
        by = parts.get(item.pk, {})
        name = item.athlete.full_name
        sub = " · ".join(x for x in (dob(item.athlete), getattr(item, "affiliation", "") or "",
                                     getattr(item, "region_text", "") or "") if x)
        gone = _ordinal_gone(by) if item.status == "DNF" else ""
        who = format_html('<span class="{}">{}</span><span class="team">{}</span>{}', "cond" if len(name) * 1.75 > CB_NAME_MM else "",
                          name, sub, format_html('<span class="team gone">{}</span>', gone) if gone else "")
        cells = [_cell(place_text(item), "pl"), _cell(item.entry_row.bib or "", "num c bib"),
                 _cell(who, "nm")] + ([] if many else [_cell(label, "mb lbl")])
        for i, code in enumerate(codes, 1):
            cells.append(_cell(combined_cell(by.get(i), code in wind_codes, wind_line), cls))
        total = result_cell(item, "", grid.nr) if not item.status else item.status
        if item.place and item.place > 1 and leader is not None and item.result_value is not None:
            total = format_html('{}<i>−{}</i>', total, int(leader - item.result_value))
        cells.append(_cell(total, "res"))
        cells += _tail_cells(item, grid, points=True)
        t.rows.append({"cls": _row_cls(item), "cells": cells})
    return t


def combined_part_table(b, items, index: int, code: str, parts: dict, *, wind: bool, reaction: bool,
                        wind_here: bool = True, only_heat: int | None = None, wind_head: bool = True,
                        reaction_head: bool = True) -> Table:
    """Протокол одного вида многоборья: место в виде, результат, ветер, очки, сумма и место после вида."""
    from types import SimpleNamespace

    rows = [(i, parts.get(i.pk, {}).get(index)) for i in items]
    rows = [(i, p) for i, p in rows if p is not None and (only_heat is None or p.heat == only_heat)]
    # серия попыток в технических видах: горизонтальные — колонки попыток, высота и шест — сетка высот
    vertical = code in ("HJ", "PV")
    horizontal = code in ("LJ", "SP", "DT", "JT")
    n_att, heights = 0, []
    if horizontal:
        n_att = max([len(p.attempts) for _, p in rows if isinstance(p.attempts, list)] + [0])
        n_att = max(n_att, 3) if n_att else 0
    if vertical:
        heights = sorted({Decimal(h) for _, p in rows if isinstance(p.attempts, dict) for h in p.attempts})
    # с сеткой высот команда пишется под фамилией (как в высоте и шесте): место отдаётся высотам
    cols = [Col("М", PL_MM, "pl"), Col("№", BIB_MM, "c"),
            Col("Фамилия, имя, команда" if heights else "Фамилия, имя", NAME_MM), Col("Дата рожд.", DOB_MM)]
    cols += [] if heights else [Col("Команда", None)]
    cols += [Col("Результат", RES_MM, "l")]
    cols += [Col(str(k + 1), ATT_MM, "att") for k in range(n_att)]
    grid_cols = per_line = 0
    col_mm = HEIGHT_COL_MM
    # колонки-слоты одной ширины во всех видах многоборья: столбцы не «гуляют», заголовок только там, где есть данные
    tail = ([Col("Ветер" if wind_head else "", 10, "r")] if wind else []) + \
        ([Col("Реакция" if reaction_head else "", REACT_MM, "r")] if reaction else []) + \
        [Col("Очки", 11, "r"), Col("Сумма", 13, "r"), Col("М", PL_MM + 2, "r")]
    if heights:
        # не влезает в строку — переносится, как в высоте и шесте
        room = Table(cols + tail)._free() - PAD_MM
        lines = max(1, -(-len(heights) * col_mm // max(room, col_mm)))
        per_line = int(-(-len(heights) // lines))
        grid_cols = per_line
        cols.append(Col(_grid_html([f"{h:.2f}" for h in heights], per_line, "gh", col_mm), round(per_line * col_mm, 2),
                        "grid"))
    cols += tail
    t = Table(cols, kind="combined-part")
    rows.sort(key=lambda r: (r[1].part_place is None, r[1].part_place or 0,
                             NO_PLACE_ORDER.get(r[1].status, 5), r[0].entry_row.bib or 0))
    for item, p in rows:
        name = item.athlete.full_name
        res = format_html('{} <span class="dqn">{}</span>', p.status, status_note_text(p.status, p.status_note)) \
            if p.status and p.status_note else (p.result or "")
        cells = [_cell(p.part_place or "", "pl"), _cell(item.entry_row.bib or "", "num c bib")]
        if heights:
            cells += [_cell(_name_team(item, NAME_MM), "nm"), _cell(dob(item.athlete), "num sm")]
        else:
            team = getattr(item, "affiliation", "") or ""
            if getattr(item, "region_text", ""):
                team = f"{team} · {item.region_text}"
            cells += [_cell(name, name_cls(name)), _cell(dob(item.athlete), "num sm"), team_cell(team)]
        cells.append(_cell(res, "res"))
        if n_att:
            fake = SimpleNamespace(attempts=p.attempts if isinstance(p.attempts, list) else [], result=p.result)
            for a in attempt_cells(fake, n_att, wind_here and code == "LJ"):
                w = wind_here and code == "LJ"
                cells.append(_cell(format_html("{}<i>{}</i>", a["m"], a["w"] or " ") if w else a["m"], a["cls"]))
        if grid_cols:
            got = {Decimal(h): c for h, c in (p.attempts.items() if isinstance(p.attempts, dict) else [])}
            cells.append(_cell(_grid_html([got.get(h, "") for h in heights], per_line, "gc", col_mm), "grid"))
        if wind:
            cells.append(_cell(wind_text(p.wind) if wind_here and not p.status else "", "num r dim"))
        if reaction:
            cells.append(_cell(f"{p.reaction:.3f}" if p.reaction is not None else "", "num r dim"))
        cells += [_cell(p.points if p.points is not None else "", "num r"),
                  _cell(format_html("<b>{}</b>", p.total) if p.total is not None else "", "num r"),
                  _cell(p.place or "", "num r dim")]
        t.rows.append({"cls": "", "cells": cells})
    return t


def summary_table(b, overall, rounds: list[tuple[int, str]], by_round: dict, marks: dict, winds: dict,
                  *, grid: Grid, wind: bool) -> Table:
    """Сводная таблица бега в несколько кругов (или нескольких забегов): все места, результат каждого круга
    с ветром, разряд, участие, очки. overall — записи в порядке мест (места финала, затем не попавшие).
    Колонки те же, что в финале и забегах: блок кругов шириной блока «Результат + Реакция»."""
    head, tail = _base_cols(b, grid, lane=True, lane_head=" ")
    width = round(grid.mid / max(len(rounds), 1), 2)
    mid = [Col(name, width, "l") for _, name in rounds]
    t = Table(head + mid + tail, kind="summary")
    last_final = max((i.place or 0) for i in overall if i.heat.round == 3) if any(i.heat.round == 3 for i in overall) else 0
    for item in overall:
        cells = _person_cells(b, item, lane=True, grid=grid)
        cells[1] = _cell("", "")                       # место «Дор» пустое: колонки как в финале и забегах
        for rnd, _ in rounds:
            src = by_round.get(rnd, {}).get(item.entry_row_id)
            res = result_cell(src, marks.get(rnd, {}).get(item.entry_row_id, ""), grid.nr) if src else ""
            if src and wind and not src.status and src.result_value is not None and winds.get(src.heat_id) is not None:
                res = format_html("{}<i>{}</i>", res, wind_text(winds.get(src.heat_id)))
            cells.append(_cell(res, "res"))
        cells += _tail_cells(item, grid, points=True)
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
            if getattr(item, "masters_place", ""):        # ветераны: место в возрастной группе
                what = f"{short} — {item.masters_place}"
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
            coaches = (", ".join(str(c) for c in a.current_coaches.all()) or ", ".join(str(c) for c in a.coaches.all())
                       or (a.coaches_text or "").strip())            # тренеры текстом из заявки, если не привязаны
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


# ─── стартовый протокол нового образца ─────────────────────────────────────────────────────────────────
# По образцам World Athletics (START LIST) и European Athletics: дорожка/порядок, номер, фамилия, дата рождения,
# команда, PB и SB; у нас ещё участие в командном зачёте. Разряда в стартовом нет (Дима, 10.12.2026).

PB_MM = 15


def start_records(event, box: list[dict]) -> list[dict]:
    """Стартовый: в каждом виде рекорд РБ, рекорд чемпионата (турнира) и лидер сезона, прочерк если нет (Дима, 10.12.2026)."""
    out = records_strip(event, box, keep_empty=True)
    meet = meet_record_label(event.competition)
    if not any(r["label"] == meet for r in out):
        rb = sum(1 for r in out if r["label"] != "Лидер сезона")
        out.insert(rb, {"label": meet, "result": "—", "holder": ""})
    return out


def start_lane_head(b) -> str:
    if b["event"].discipline.group == "relay":
        return relay_lane_head(b)
    return "Дор" if b.get("has_lanes") else "Пор"


def start_table(b, items, *, team: bool) -> Table:
    """Забег или группа стартового протокола: те же ширины фамилии и даты, что в итоговом."""
    cols = [Col(start_lane_head(b), LANE_MM, "c"), Col("№", BIB_MM, "c"), Col("Фамилия, имя", NAME_MM),
            Col("Дата рожд.", DOB_MM), Col("Команда", None),
            Col("PB", PB_MM, "r"), Col("SB", PB_MM, "r")] + ([Col("Уч.", PART_MM, "c")] if team else [])
    t = Table(cols, kind="start")
    for item in items:
        name = item.athlete.full_name
        cells = [_cell(item.position, "num c"), _cell(item.entry_row.bib or "", "num c bib"),
                 _cell(name_with_card(name, getattr(item, "prior_card", "")), name_cls(name)), _cell(dob(item.athlete), "num sm"),
                 team_cell(getattr(item, "affiliation", "")),
                 _cell(hundredths_text(getattr(item, "pb", "") or "").split(" (")[0], "num r"),
                 _cell(hundredths_text(getattr(item, "sb", "") or "").split(" (")[0], "num r")]
        if team:
            cells.append(_cell(participation(item), "c"))
        t.rows.append({"cls": "", "cells": cells})
    return t


def relay_start_table(b, items, *, team: bool) -> Table:
    """Эстафета: команда, под ней заявленный состав по этапам (номер, фамилия и имя, дата рождения)."""
    cols = [Col(start_lane_head(b), LANE_MM, "c"), Col("", BIB_MM, "c"), Col("Команда · состав по этапам", None)] + \
        ([Col("Уч.", PART_MM, "c")] if team else [])
    t = Table(cols, kind="relay")
    for item in items:
        name = relay_team_name(item)
        cells = [_cell(item.position, "num c"), _cell(""), _cell(name, name_cls(name, 120))]
        if team:
            cells.append(_cell(participation(item), "c"))
        people = relay_members(item)
        t.rows.append({"cls": "team" if people else "", "cells": cells, "members": people, "span": len(cols) - 2})
    return t


START_LEGEND = [
    ("Дор / Пор", "дорожка / порядок выступления"), ("PB", "личный рекорд"), ("SB", "лучший результат сезона"),
("Q / q", "выход в следующий круг по месту / по времени или результату"),
]


def start_participants(blocks, competition) -> list[dict]:
    """Список участников по командам для сборника стартовых: виды каждого спортсмена вместо мест."""
    for b in blocks:
        if b["event"].discipline.group == "relay":
            b["overall"] = []
            continue
        seen, items = set(), []
        for heat in b["heats"]:
            for item in heat.entries.all():
                if item.athlete_id not in seen:
                    seen.add(item.athlete_id)
                    item.place, item.result = None, ""
                    items.append(item)
        b["overall"] = items
    rows = participants(blocks, competition)
    for team in rows:
        for r in team["rows"]:
            r["events"] = r["events"].replace(" — —", "")
    return rows
