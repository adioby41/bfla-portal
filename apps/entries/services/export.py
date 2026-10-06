"""Выгрузка заявок в Excel в колонках листа «заявки» судейской программы."""

from io import BytesIO

from openpyxl import Workbook
from openpyxl.styles import Font

# Одна графа «Принадлежность»: область (две через дефис), страна или спортивная школа
HEADER = ["Пол", "Вид", "№ участника", "Фамилия, имя", "Name of athlete", "Дата рождения  (полностью)",
          "Принадлежность", "заявленный результат", None, "участие", "Тренер"]

SEX = {"M": "м", "F": "ж"}
PARTICIPATION = {"k": "к", "l": "л", "vk": "в/к"}


def discipline_cell(short_name: str):
    """Беговые виды судейская программа хранит числом: 800, 1500."""
    return int(short_name) if short_name.isdigit() else short_name


def row_values(row, mode: str = "region") -> list:
    athlete = row.athlete
    latin = f"{athlete.last_name_lat.upper()} {athlete.first_name_lat}".strip()
    return [
        SEX[athlete.sex],
        discipline_cell(row.event.discipline.short_name or row.event.discipline.name),
        row.bib,
        athlete.full_name,
        latin,
        athlete.birth_date,
        athlete.affiliation_for(mode),
        row.seed_result,
        None,
        PARTICIPATION[row.participation],
        athlete.coaches_text or (str(athlete.coach) if athlete.coach_id else ""),
    ]


def entry_rows_xlsx(rows, mode: str = "region") -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = "заявки"
    ws.append(HEADER)
    for cell in ws[1]:
        cell.font = Font(bold=True)
    rows = rows.select_related("athlete__region", "athlete__region2", "athlete__school", "athlete__coach",
                               "event__discipline").order_by("event__discipline__sort_order", "athlete__last_name")
    for row in rows:
        ws.append(row_values(row, mode))
        ws.cell(ws.max_row, 6).number_format = "DD.MM.YYYY"
    for col, width in zip("ABCDEFGHIJK", [5, 10, 8, 26, 26, 12, 24, 12, 3, 8, 30]):
        ws.column_dimensions[col].width = width
    buf = BytesIO()
    wb.save(buf)
    return buf.getvalue()
