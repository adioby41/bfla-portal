"""Загрузка мероприятий в два этапа: 1) список соревнований, 2) группы и программа каждого из них.

Разбор файла чистый: на входе байты xlsx, на выходе строки-словари и ошибки с номерами строк.
Запись в базу делает apply_* с уже проверенными данными.
"""

from dataclasses import dataclass, field
from datetime import date, datetime, time
from io import BytesIO

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Font, PatternFill
from openpyxl.worksheet.datavalidation import DataValidation

from apps.accounts.uploads import open_workbook

LEVELS = {"чемпионат": "championship", "первенство": "youth", "кубок": "cup", "открытые старты": "open",
          "другое": "other"}
SEASONS = {"шорт-трек": "indoor", "манеж": "indoor", "стадион": "outdoor", "шоссе": "road", "кросс": "cross"}
AFFILIATION = {"область": "region", "спортивная школа": "school"}
CATEGORIES = {"u14": "U14", "u16": "U16", "u18": "U18", "u20": "U20", "u23": "U23", "взрослые": "SEN", "sen": "SEN", "ветераны": "MAS", "mas": "MAS"}
SEX = {"м": "M", "ж": "F"}

COMPETITION_HEADER = ["Название", "Тип", "Формат", "Город", "Место", "Начало", "Окончание", "Приём заявок с",
                      "Приём заявок до", "Принадлежность", "Лимит в виде", "Видов на спортсмена", "Контакты",
                      "Командный зачёт"]
GROUPS_HEADER = ["Группа", "Год рождения с", "Год рождения по"]
PROGRAM_HEADER = ["Дата", "Время", "Вид", "Пол", "Группа", "Лимит в виде", "Норматив", "Круг"]
ROUNDS = {"": "", "один круг": "", "забеги": "heats", "квалификация": "heats", "полуфинал": "semi",
          "финал": "final", "финал а": "finalA", "финал б": "finalB"}


@dataclass
class Parsed:
    rows: list[dict] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)


def _text(value) -> str:
    if value is None:
        return ""
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    return " ".join(str(value).split())


def _date(value) -> date | None:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    text = _text(value)
    for fmt in ("%d.%m.%Y", "%Y-%m-%d", "%d.%m.%y"):
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            pass
    return None


def _datetime(value) -> datetime | None:
    if isinstance(value, datetime):
        return value
    if isinstance(value, date):
        return datetime.combine(value, time(23, 59))
    text = _text(value)
    for fmt in ("%d.%m.%Y %H:%M", "%d.%m.%Y %H.%M", "%Y-%m-%d %H:%M", "%d.%m.%Y"):
        try:
            parsed = datetime.strptime(text, fmt)
            return parsed if "%H" in fmt else datetime.combine(parsed.date(), time(23, 59))
        except ValueError:
            pass
    return None


def _time(value) -> time | None:
    if isinstance(value, time):
        return value
    if isinstance(value, datetime):
        return value.time()
    if isinstance(value, float) and 0 <= value < 1:  # время как доля суток
        minutes = round(value * 24 * 60)
        return time(minutes // 60, minutes % 60)
    text = _text(value).replace(".", ":")
    try:
        return datetime.strptime(text, "%H:%M").time()
    except ValueError:
        return None


def _int(value) -> int | None:
    text = _text(value)
    return int(text) if text.isdigit() else None


def _sheet_rows(content: bytes, sheet: str | None, header: list[str], optional_tail: int = 0):
    try:
        wb = open_workbook(content, data_only=True)
    except Exception as exc:  # noqa: BLE001
        raise ValueError("Не удалось прочитать файл. Нужен .xlsx из шаблона.") from exc
    if sheet:
        if sheet not in wb.sheetnames:
            raise ValueError(f"В файле нет листа «{sheet}».")
        ws = wb[sheet]
    else:
        ws = wb.active
    got = [_text(c.value) for c in ws[1]][: len(header)]
    # Необязательные последние столбцы: старый файл без них тоже принимается
    base = len(header) - optional_tail
    if optional_tail and got == header[:base]:
        got = header
    if got != header:
        raise ValueError(f"Лист «{ws.title}»: колонки не совпадают с шаблоном ({', '.join(header)}).")
    for idx, values in enumerate(ws.iter_rows(min_row=2, max_col=len(header), values_only=True), start=2):
        if any(v not in (None, "") for v in values):
            yield idx, dict(zip(header, values))


def parse_competitions(content: bytes) -> Parsed:
    result = Parsed()
    for idx, raw in _sheet_rows(content, None, COMPETITION_HEADER, optional_tail=1):
        errors = []
        name = _text(raw["Название"])
        level = LEVELS.get(_text(raw["Тип"]).lower(), "championship" if not _text(raw["Тип"]) else None)
        season = SEASONS.get(_text(raw["Формат"]).lower(), "outdoor" if not _text(raw["Формат"]) else None)
        affiliation = AFFILIATION.get(_text(raw["Принадлежность"]).lower() or "область")
        start, end = _date(raw["Начало"]), _date(raw["Окончание"]) or _date(raw["Начало"])
        deadline = _datetime(raw["Приём заявок до"])
        opens = _datetime(raw["Приём заявок с"]) if _text(raw["Приём заявок с"]) else None
        if not name:
            errors.append("нет названия")
        if level is None:
            errors.append("тип: чемпионат, первенство, кубок, открытые старты или другое")
        if season is None:
            errors.append("формат: стадион, шорт-трек, шоссе или кросс")
        if affiliation is None:
            errors.append("принадлежность: область или спортивная школа")
        if not _text(raw["Город"]):
            errors.append("нет города")
        if start is None:
            errors.append("дата начала в формате дд.мм.гггг")
        if deadline is None:
            errors.append("приём заявок до: дд.мм.гггг чч:мм")
        if start and end and end < start:
            errors.append("окончание раньше начала")
        if errors:
            result.errors.append(f"Строка {idx}: " + "; ".join(errors))
            continue
        result.rows.append({
            "name": name, "level": level, "season": season, "city": _text(raw["Город"]),
            "venue": _text(raw["Место"]), "start_date": start, "end_date": end, "entries_open_at": opens,
            "entries_deadline": deadline, "affiliation_mode": affiliation,
            "team_limit": _int(raw["Лимит в виде"]) or 3, "max_team_disciplines": _int(raw["Видов на спортсмена"]) or 2,
            "contacts": _text(raw["Контакты"]),
            "team_scoring": _text(raw.get("Командный зачёт")).lower() not in ("нет", "no", "0", "-", "личное"),
        })
    return result


def parse_program(content: bytes, disciplines: dict[str, str]) -> tuple[Parsed, Parsed]:
    """(группы, программа). disciplines: название или короткое название в нижнем регистре → код дисциплины."""
    groups, program = Parsed(), Parsed()
    for idx, raw in _sheet_rows(content, "Группы", GROUPS_HEADER):
        category = CATEGORIES.get(_text(raw["Группа"]).lower())
        if category is None:
            groups.errors.append(f"Группы, строка {idx}: группа U14, U16, U18, U20, U23 или Взрослые")
            continue
        groups.rows.append({"category": category, "birth_year_from": _int(raw["Год рождения с"]),
                            "birth_year_to": _int(raw["Год рождения по"])})
    known_groups = {g["category"] for g in groups.rows}
    for idx, raw in _sheet_rows(content, "Программа", PROGRAM_HEADER, optional_tail=1):
        errors = []
        day, at = _date(raw["Дата"]), _time(raw["Время"])
        code = disciplines.get(_text(raw["Вид"]).lower())
        sex = SEX.get(_text(raw["Пол"]).lower())
        category = CATEGORIES.get(_text(raw["Группа"]).lower())
        if day is None:
            errors.append("дата дд.мм.гггг")
        if _text(raw["Время"]) and at is None:
            errors.append("время чч:мм")
        if code is None:
            errors.append(f"вида «{_text(raw['Вид'])}» нет в справочнике дисциплин")
        if sex is None:
            errors.append("пол м или ж")
        round_text = _text(raw.get("Круг", "")).lower()
        if round_text not in ROUNDS:
            errors.append("круг: забеги, квалификация, полуфинал, финал, финал А, финал Б или пусто")
        if category is None:
            errors.append("группа U14, U16, U18, U20, U23 или Взрослые")
        elif category not in known_groups:
            errors.append(f"группы {_text(raw['Группа'])} нет на листе «Группы»")
        if errors:
            program.errors.append(f"Программа, строка {idx}: " + "; ".join(errors))
            continue
        program.rows.append({"date": day, "time": at, "discipline": code, "sex": sex, "category": category,
                             "team_limit": _int(raw["Лимит в виде"]), "standard": _text(raw["Норматив"]),
                             "round": ROUNDS.get(round_text, "")})
    return groups, program


def _styled(ws, header):
    ws.append(header)
    for cell in ws[1]:
        cell.font = Font(bold=True)
        cell.fill = PatternFill("solid", fgColor="EDC168")
        ws.column_dimensions[cell.column_letter].width = max(14, len(str(cell.value)) + 4)


def _list(ws, column: str, values: list[str], rows: int = 300):
    dv = DataValidation(type="list", formula1='"' + ",".join(values) + '"', allow_blank=True)
    dv.add(f"{column}2:{column}{rows}")
    ws.add_data_validation(dv)


def competitions_template() -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = "Соревнования"
    _styled(ws, COMPETITION_HEADER)
    ws.append(["Открытый чемпионат Брестской области", "Чемпионат", "Шорт-трек", "Брест", "легкоатлетический манеж",
               "20.02.2027", "21.02.2027", "", "17.02.2027 18:00", "Область", 3, 2, "Секретарь: +375 …", "Да"])
    ws.column_dimensions["A"].width = 46
    _list(ws, "B", ["Чемпионат", "Первенство", "Кубок", "Открытые старты", "Другое"])
    _list(ws, "C", ["Стадион", "Шорт-трек", "Шоссе", "Кросс"])
    _list(ws, "J", ["Область", "Спортивная школа"])
    _list(ws, "N", ["Да", "Нет"])
    buf = BytesIO()
    wb.save(buf)
    return buf.getvalue()


def program_template(disciplines: list[str]) -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = "Группы"
    _styled(ws, GROUPS_HEADER)
    for row in (["U18", 2010, 2011], ["U20", 2008, 2009], ["Взрослые", "", 2007]):
        ws.append(row)
    _list(ws, "A", ["U14", "U16", "U18", "U20", "U23", "Взрослые"], 20)
    program = wb.create_sheet("Программа")
    _styled(program, PROGRAM_HEADER)
    program.append(["20.02.2027", "14:20", "60 м", "м", "Взрослые", "", "", "Забеги"])
    program.append(["20.02.2027", "16:05", "60 м", "м", "Взрослые", "", "", "Финал"])
    program.column_dimensions["C"].width = 28
    names = wb.create_sheet("Дисциплины")
    for i, name in enumerate(disciplines, start=1):
        names[f"A{i}"] = name
    names.sheet_state = "hidden"
    dv = DataValidation(type="list", formula1=f"=Дисциплины!$A$1:$A${len(disciplines)}", allow_blank=True)
    dv.add("C2:C500")
    program.add_data_validation(dv)
    _list(program, "D", ["м", "ж"], 500)
    _list(program, "E", ["U14", "U16", "U18", "U20", "U23", "Взрослые"], 500)
    _list(program, "H", ["Забеги", "Квалификация", "Полуфинал", "Финал", "Финал А", "Финал Б"], 500)
    for r in range(2, 501):
        program.cell(r, 2).number_format = "@"
    buf = BytesIO()
    wb.save(buf)
    return buf.getvalue()
