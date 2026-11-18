"""Загрузка списком из Excel: спортивные учреждения, тренеры, спортсмены.

Разбор файла не трогает базу: справочники (регионы, учреждения) передаются словарями.
Если хотя бы в одной строке ошибка, ничего не записывается и показываются номера строк.
"""

from dataclasses import dataclass, field
from datetime import date, datetime
from io import BytesIO

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Font, PatternFill
from openpyxl.worksheet.datavalidation import DataValidation

from apps.accounts.uploads import open_workbook

SCHOOL_HEADER = ["Название", "Тип", "Регион", "Адрес"]
COACH_HEADER = ["Фамилия", "Имя", "Отчество", "Место работы", "Категория"]
# Дата рождения тренера необязательна: старые файлы без неё тоже принимаются; на сайте она не показывается
COACH_HEADER_FULL = COACH_HEADER + ["Дата рождения"]
ATHLETE_HEADER = ["Фамилия", "Имя", "Отчество", "Фамилия латиницей", "Имя латиницей", "Пол", "Дата рождения",
                  "Регион", "Второй регион", "Учреждение", "Тренеры"]
SEX = {"м": "M", "ж": "F"}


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


def _rows(content: bytes, header: list[str], optional_tail: int = 0):
    try:
        wb = open_workbook(content, data_only=True)
    except Exception as exc:  # noqa: BLE001
        raise ValueError("Не удалось прочитать файл. Нужен .xlsx из шаблона.") from exc
    ws = wb.active
    got = [_text(c.value) for c in ws[1]][: len(header)]
    if optional_tail and got[: len(header) - optional_tail] == header[: len(header) - optional_tail]             and all(g in ("", header[i]) for i, g in enumerate(got) if i >= len(header) - optional_tail):
        got = header  # необязательные последние колонки могут отсутствовать
    if got != header:
        raise ValueError("Колонки не совпадают с шаблоном: " + ", ".join(header))
    for idx, values in enumerate(ws.iter_rows(min_row=2, max_col=len(header), values_only=True), start=2):
        if any(v not in (None, "") for v in values):
            yield idx, dict(zip(header, values))


def _norm(name: str) -> str:
    return _text(name).casefold().replace(" ", "")


def parse_schools(content: bytes, regions: dict[str, int]) -> Parsed:
    """regions: нормализованное название региона → id."""
    result = Parsed()
    for idx, raw in _rows(content, SCHOOL_HEADER):
        name, region = _text(raw["Название"]), regions.get(_norm(raw["Регион"]))
        errors = []
        if not name:
            errors.append("нет названия")
        if region is None:
            errors.append(f"регион «{_text(raw['Регион'])}» не найден")
        if errors:
            result.errors.append(f"Строка {idx}: " + "; ".join(errors))
            continue
        result.rows.append({"name": name, "kind": _text(raw["Тип"]), "region_id": region,
                            "address": _text(raw["Адрес"])})
    return result


def parse_coaches(content: bytes, schools: dict[str, int]) -> Parsed:
    """schools: нормализованное название учреждения → id."""
    result = Parsed()
    for idx, raw in _rows(content, COACH_HEADER_FULL, optional_tail=1):
        last = _text(raw["Фамилия"])
        school_name = _text(raw["Место работы"])
        school = schools.get(_norm(school_name)) if school_name else None
        birth_text = _text(raw.get("Дата рождения"))
        birth = _date(raw.get("Дата рождения")) if birth_text else None
        errors = []
        if not last:
            errors.append("нет фамилии")
        if birth_text and birth is None:
            errors.append("дата рождения дд.мм.гггг")
        if school_name and school is None:
            errors.append(f"учреждения «{school_name}» нет в справочнике, сначала загрузите учреждения")
        if errors:
            result.errors.append(f"Строка {idx}: " + "; ".join(errors))
            continue
        result.rows.append({"last_name": last, "first_name": _text(raw["Имя"]), "middle_name": _text(raw["Отчество"]),
                            "school_id": school, "category": _text(raw["Категория"]), "birth_date": birth})
    return result


def parse_athletes(content: bytes, regions: dict[str, int], schools: dict[str, int]) -> Parsed:
    result = Parsed()
    for idx, raw in _rows(content, ATHLETE_HEADER):
        errors = []
        last, first = _text(raw["Фамилия"]), _text(raw["Имя"])
        sex = SEX.get(_text(raw["Пол"]).lower())
        birth = _date(raw["Дата рождения"])
        region = regions.get(_norm(raw["Регион"]))
        region2_name = _text(raw["Второй регион"])
        region2 = regions.get(_norm(region2_name)) if region2_name else None
        school_name = _text(raw["Учреждение"])
        school = schools.get(_norm(school_name)) if school_name else None
        if not last or not first:
            errors.append("нужны фамилия и имя")
        if sex is None:
            errors.append("пол м или ж")
        if birth is None:
            errors.append("дата рождения дд.мм.гггг")
        if region is None:
            errors.append(f"регион «{_text(raw['Регион'])}» не найден")
        if region2_name and region2 is None:
            errors.append(f"второй регион «{region2_name}» не найден")
        if school_name and school is None:
            errors.append(f"учреждения «{school_name}» нет в справочнике")
        if errors:
            result.errors.append(f"Строка {idx}: " + "; ".join(errors))
            continue
        result.rows.append({
            "last_name": last, "first_name": first, "middle_name": _text(raw["Отчество"]),
            "last_name_lat": _text(raw["Фамилия латиницей"]).title(), "first_name_lat": _text(raw["Имя латиницей"]),
            "sex": sex, "birth_date": birth, "region_id": region, "region2_id": region2, "school_id": school,
            "coaches_text": _text(raw["Тренеры"])[:255],
        })
    return result


def template(header: list[str], example: list, lists: dict[str, list[str]] | None = None) -> bytes:
    """Шаблон: заголовок, строка-пример и выпадающие списки {буква колонки: значения}."""
    wb = Workbook()
    ws = wb.active
    ws.title = "Список"
    ws.append(header)
    for cell in ws[1]:
        cell.font = Font(bold=True)
        cell.fill = PatternFill("solid", fgColor="EDC168")
        ws.column_dimensions[cell.column_letter].width = max(16, len(str(cell.value)) + 4)
    ws.append(example)
    ws.freeze_panes = "A2"
    if lists:
        source = wb.create_sheet("Списки")
        for n, (col, values) in enumerate(lists.items(), start=1):
            letter = chr(ord("A") + n - 1)
            for i, value in enumerate(values, start=1):
                source[f"{letter}{i}"] = value
            dv = DataValidation(type="list", formula1=f"=Списки!${letter}$1:${letter}${max(len(values), 1)}",
                                allow_blank=True)
            dv.add(f"{col}2:{col}2000")
            ws.add_data_validation(dv)
        source.sheet_state = "hidden"
    buf = BytesIO()
    wb.save(buf)
    return buf.getvalue()
