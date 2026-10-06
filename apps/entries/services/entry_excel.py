"""Заявка через Excel: шаблон с выпадающими списками и загрузка заполненного файла обратно.

Шаблон: лист «Заявка» (Пол, Вид, Спортсмен, Принадлежность, Заявочный результат, Участие) и
скрытый лист «Списки», откуда берутся значения выпадающих списков. Спортсмен выбирается из базы
организации в виде «Фамилия Имя, дд.мм.гггг», поэтому опечатки в ФИО исключены.
"""

from dataclasses import dataclass
from datetime import date, datetime, time
from io import BytesIO

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Font, PatternFill
from openpyxl.worksheet.datavalidation import DataValidation

HEADER = ["Пол", "Вид", "Спортсмен", "Принадлежность", "Заявочный результат", "Участие"]
SEX_LABELS = {"M": "м", "F": "ж"}
PARTICIPATION_LABELS = {"k": "к", "l": "л", "vk": "в/к"}
MAX_ROWS = 500


def athlete_label(last_name: str, first_name: str, birth_date: date) -> str:
    return f"{last_name} {first_name}, {birth_date:%d.%m.%Y}"


@dataclass
class TemplateRow:
    sex: str
    event: str
    athlete: str
    affiliation: str
    result: str
    participation: str


def build_template(title: str, events: list[str], athletes: list[str], affiliations: list[str],
                   rows: list[TemplateRow]) -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = "Заявка"
    ws.append(HEADER)
    for cell in ws[1]:
        cell.font = Font(bold=True)
        cell.fill = PatternFill("solid", fgColor="EDC168")
    for row in rows:
        ws.append([row.sex, row.event, row.athlete, row.affiliation, row.result, row.participation])
    for r in range(2, MAX_ROWS + 1):
        ws.cell(r, 5).number_format = "@"  # результат текстом, чтобы Excel не превращал его во время
    for col, width in zip("ABCDEF", [6, 30, 40, 24, 20, 10]):
        ws.column_dimensions[col].width = width
    ws.freeze_panes = "A2"

    lists = wb.create_sheet("Списки")
    columns = {"A": events, "B": athletes, "C": affiliations, "D": ["м", "ж"], "E": ["к", "л", "в/к"]}
    for col, values in columns.items():
        for i, value in enumerate(values, start=1):
            lists[f"{col}{i}"] = value
    lists.sheet_state = "hidden"

    def dropdown(column: str, source_col: str, count: int, prompt: str):
        dv = DataValidation(type="list", formula1=f"=Списки!${source_col}$1:${source_col}${max(count, 1)}",
                            allow_blank=True, showErrorMessage=True, errorTitle="Значение не из списка",
                            error=prompt)
        dv.add(f"{column}2:{column}{MAX_ROWS}")
        ws.add_data_validation(dv)

    dropdown("A", "D", 2, "Пол: м или ж")
    dropdown("B", "A", len(events), "Выберите вид из программы соревнования")
    dropdown("C", "B", len(athletes), "Выберите спортсмена из базы вашей организации")
    dropdown("D", "C", len(affiliations), "Принадлежность вашей организации")
    dropdown("F", "E", 3, "Участие: к, л или в/к")

    info = wb.create_sheet("Как заполнять")
    for line in [
        title,
        "Одна строка = спортсмен в одном виде. Значения выбираются из выпадающих списков.",
        "Заявочный результат: бег 7.25 или 1:58.40, прыжки и метания 6.80, многоборье очками.",
        "Участие: к командный зачёт, л лично, в/к вне конкурса.",
        "Спортсмена нет в списке? Его нужно сначала добавить в базу через федерацию.",
        "Загрузите файл на странице заявки кнопкой «Загрузить из Excel», затем проверьте и отправьте заявку.",
    ]:
        info.append([line])
    info.column_dimensions["A"].width = 110
    buf = BytesIO()
    wb.save(buf)
    return buf.getvalue()


@dataclass
class UploadRow:
    row_no: int
    sex: str
    event: str
    athlete: str
    affiliation: str
    result: str
    participation: str


def _text(value) -> str:
    if value is None:
        return ""
    if isinstance(value, time):
        # Excel превращает «1:58.40» во время суток: возвращаем запись результата
        seconds = value.hour * 3600 + value.minute * 60 + value.second + value.microsecond / 1_000_000
        minutes, secs = divmod(seconds, 60)
        return f"{int(minutes)}:{secs:05.2f}"
    if isinstance(value, datetime):
        value = value.date()
    if isinstance(value, date):
        return value.strftime("%d.%m.%Y")
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    return " ".join(str(value).split())


def read_upload(content: bytes) -> list[UploadRow]:
    """Строки листа «Заявка». Пустые строки пропускаются. Ошибка формата файла поднимается как ValueError."""
    try:
        wb = load_workbook(BytesIO(content), data_only=True)
    except Exception as exc:  # noqa: BLE001 — любой битый файл для пользователя одно и то же
        raise ValueError("Не удалось прочитать файл. Нужен .xlsx из шаблона заявки.") from exc
    ws = wb["Заявка"] if "Заявка" in wb.sheetnames else wb.active
    header = [_text(c.value) for c in ws[1]][: len(HEADER)]
    if header != HEADER:
        raise ValueError("Колонки не совпадают с шаблоном. Скачайте шаблон заново и заполните его.")
    rows = []
    for idx, values in enumerate(ws.iter_rows(min_row=2, max_col=len(HEADER), values_only=True), start=2):
        cells = [_text(v) for v in values]
        if not any(cells):
            continue
        rows.append(UploadRow(idx, *cells))
    return rows
