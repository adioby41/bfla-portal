"""Заявка через Excel: шаблон с выпадающими списками и загрузка заполненного файла обратно.

Шаблон: лист «Заявка» (Спортсмен, Вид, Заявочный результат, Участие) и скрытый лист «Списки».
Спортсмен выбирается из базы организации в виде «Фамилия Имя, дд.мм.гггг», а список видов
в соседней ячейке зависит от пола выбранного спортсмена: мужчине видны только мужские виды.
"""

from dataclasses import dataclass
from datetime import date, datetime, time
import zipfile
from io import BytesIO

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Font, PatternFill
from openpyxl.workbook.defined_name import DefinedName
from openpyxl.worksheet.datavalidation import DataValidation

from apps.accounts.uploads import open_workbook

HEADER = ["Спортсмен", "Вид", "Заявочный результат", "Участие"]
SEX_LABELS = {"M": "м", "F": "ж"}
PARTICIPATION_LABELS = {"k": "к", "l": "л", "vk": "в/к"}
MAX_ROWS = 500
# Шаблон заявки весит десятки килобайт: больше 5 МБ это чужой файл или попытка положить сервер
MAX_UPLOAD_BYTES = 5 * 1024 * 1024
# xlsx это zip: распакованный объём тоже ограничен (защита от zip-бомбы)
MAX_UNPACKED_BYTES = 50 * 1024 * 1024


def athlete_label(last_name: str, first_name: str, birth_date: date) -> str:
    return f"{last_name} {first_name}, {birth_date:%d.%m.%Y}"


@dataclass
class TemplateRow:
    athlete: str
    event: str
    result: str
    participation: str


def build_template(title: str, events: dict[str, list[str]], athletes: list[tuple[str, str]],
                   rows: list[TemplateRow]) -> bytes:
    """events: {"M": [виды], "F": [виды]}; athletes: [(подпись, "M"/"F")]."""
    wb = Workbook()
    ws = wb.active
    ws.title = "Заявка"
    ws.append(HEADER)
    for cell in ws[1]:
        cell.font = Font(bold=True)
        cell.fill = PatternFill("solid", fgColor="EDC168")
    for row in rows:
        ws.append([row.athlete, row.event, row.result, row.participation])
    for r in range(2, MAX_ROWS + 1):
        ws.cell(r, 3).number_format = "@"  # результат текстом, чтобы Excel не превращал его во время
    for col, width in zip("ABCD", [42, 32, 20, 10]):
        ws.column_dimensions[col].width = width
    ws.freeze_panes = "A2"

    # Списки: A спортсмены, B их пол (M/F), C мужские виды, D женские виды, E участие
    lists = wb.create_sheet("Списки")
    for i, (label, sex) in enumerate(athletes, start=1):
        lists[f"A{i}"] = label
        lists[f"B{i}"] = sex
    for col, values in (("C", events.get("M", [])), ("D", events.get("F", [])), ("E", ["к", "л", "в/к"])):
        for i, value in enumerate(values, start=1):
            lists[f"{col}{i}"] = value
    lists.sheet_state = "hidden"
    # Именованные диапазоны видов по полу: events_M и events_F
    for sex, col in (("M", "C"), ("F", "D")):
        count = max(len(events.get(sex, [])), 1)
        wb.defined_names[f"events_{sex}"] = DefinedName(f"events_{sex}", attr_text=f"Списки!${col}$1:${col}${count}")

    def validation(formula: str, cells: str, prompt: str):
        dv = DataValidation(type="list", formula1=formula, allow_blank=True, showErrorMessage=True,
                            errorTitle="Значение не из списка", error=prompt)
        dv.add(cells)
        ws.add_data_validation(dv)

    validation(f"=Списки!$A$1:$A${max(len(athletes), 1)}", f"A2:A{MAX_ROWS}",
               "Выберите спортсмена из базы вашей организации")
    # Вид: список зависит от пола спортсмена в той же строке
    validation('=INDIRECT("events_"&VLOOKUP($A2,Списки!$A:$B,2,FALSE))', f"B2:B{MAX_ROWS}",
               "Сначала выберите спортсмена, затем вид из программы для его пола")
    validation("=Списки!$E$1:$E$3", f"D2:D{MAX_ROWS}", "Участие: к, л или в/к")

    info = wb.create_sheet("Как заполнять")
    for line in [
        title,
        "Одна строка = спортсмен в одном виде. Сначала выберите спортсмена, затем вид: в списке только виды его пола.",
        "Заявочный результат: бег 7.25 или 1:58.40, прыжки и метания 6.80, многоборье очками.",
        "Если у спортсмена есть SB, заявочный результат подставится из него автоматически.",
        "Участие: к командный зачёт, л лично, в/к вне конкурса. Принадлежность берётся из карточки спортсмена.",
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
    athlete: str
    event: str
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
    if len(content) > MAX_UPLOAD_BYTES:
        raise ValueError("Файл слишком большой для шаблона заявки.")
    try:
        with zipfile.ZipFile(BytesIO(content)) as archive:
            unpacked = sum(info.file_size for info in archive.infolist())
    except zipfile.BadZipFile as exc:
        raise ValueError("Не удалось прочитать файл. Нужен .xlsx из шаблона заявки.") from exc
    if unpacked > MAX_UNPACKED_BYTES:
        raise ValueError("Файл слишком большой для шаблона заявки.")
    try:
        wb = open_workbook(content, data_only=True)
    except Exception as exc:  # noqa: BLE001 — любой битый файл для пользователя одно и то же
        raise ValueError("Не удалось прочитать файл. Нужен .xlsx из шаблона заявки.") from exc
    ws = wb["Заявка"] if "Заявка" in wb.sheetnames else wb.active
    header = [_text(c.value) for c in ws[1]][: len(HEADER)]
    if header != HEADER:
        raise ValueError("Колонки не совпадают с шаблоном. Скачайте шаблон заново и заполните его.")
    rows = []
    for idx, values in enumerate(ws.iter_rows(min_row=2, max_row=MAX_ROWS + 1, max_col=len(HEADER), values_only=True), start=2):
        cells = [_text(v) for v in values]
        if not any(cells):
            continue
        rows.append(UploadRow(idx, *cells))
    return rows
