"""Импорт спортсменов из листа «заявки» судейского Excel.

Разбор строк (parse_entry_rows) чистый и не трогает базу. В одном файле спортсмен
встречается столько раз, сколько у него заявленных видов, строки сливаются по
фамилии, имени и дате рождения.
"""

from collections import Counter
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path

from apps.accounts.services.regions import INITIAL_REGIONS, split_affiliation

HOME_REGIONS = {name for name, _, _ in INITIAL_REGIONS}

# Заголовки колонок листа «заявки» → поле
COLUMNS = {
    "пол": "sex",
    "вид": "discipline",
    "фамилия, имя": "name",
    "name of athlete": "name_lat",
    "дата рождения (полностью)": "birth_date",
    "область": "affiliation",
    "принадлежность": "department",
    "тренер": "coaches",
}

SEX = {"м": "M", "ж": "F"}
RELAY = "эст"


@dataclass
class ParsedAthlete:
    last_name: str
    first_name: str
    birth_date: date
    sex: str
    last_name_lat: str = ""
    first_name_lat: str = ""
    region: str = ""
    region2: str | None = None
    department: str = ""
    coaches_text: str = ""
    disciplines: list[str] = field(default_factory=list)
    rows: list[int] = field(default_factory=list)

    @property
    def key(self) -> tuple[str, str, date]:
        return (self.last_name.lower(), self.first_name.lower(), self.birth_date)

    @property
    def is_foreign(self) -> bool:
        return self.region not in HOME_REGIONS


@dataclass
class ParseResult:
    athletes: list[ParsedAthlete]
    warnings: list[str]


def _clean(value) -> str:
    if value is None:
        return ""
    return " ".join(str(value).split())


def split_name(full: str) -> tuple[str, str]:
    """«Карпук Дмитрий» → ("Карпук", "Дмитрий"). Фамилия первым словом."""
    parts = _clean(full).split(" ", 1)
    return parts[0], parts[1] if len(parts) > 1 else ""


def split_latin_name(full: str) -> tuple[str, str]:
    """«KARPUK Dzmitry» → ("Karpuk", "Dzmitry")."""
    last, first = split_name(full)
    return last.title(), first


def _to_date(value) -> date | None:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    text = _clean(value)
    for fmt in ("%d.%m.%Y", "%Y-%m-%d"):
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            pass
    return None


def _discipline_key(value) -> str:
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    return _clean(value)


def map_header(header_row) -> dict[str, int]:
    """Номер колонки для каждого известного поля по строке заголовков."""
    result = {}
    for idx, title in enumerate(header_row):
        key = COLUMNS.get(_clean(title).lower())
        if key and key not in result:
            result[key] = idx
    missing = {"sex", "name", "birth_date", "affiliation"} - result.keys()
    if missing:
        raise ValueError(f"в листе нет колонок: {', '.join(sorted(missing))}")
    return result


def parse_entry_rows(header_row, rows, first_row_number: int = 2) -> ParseResult:
    columns = map_header(header_row)
    warnings: list[str] = []
    merged: dict[tuple, ParsedAthlete] = {}
    affiliations: dict[tuple, Counter] = {}

    def cell(row, name):
        idx = columns.get(name)
        return row[idx] if idx is not None and idx < len(row) else None

    for offset, row in enumerate(rows):
        row_no = first_row_number + offset
        name = _clean(cell(row, "name"))
        if not name:
            continue
        last, first = split_name(name)
        birth = _to_date(cell(row, "birth_date"))
        sex = SEX.get(_clean(cell(row, "sex")).lower())
        affiliation = _clean(cell(row, "affiliation"))
        if birth is None or sex is None or not affiliation:
            warnings.append(f"строка {row_no}: {name}: нет даты рождения, пола или области, пропущена")
            continue

        athlete = ParsedAthlete(last_name=last, first_name=first, birth_date=birth, sex=sex)
        existing = merged.get(athlete.key)
        if existing is None:
            last_lat, first_lat = split_latin_name(_clean(cell(row, "name_lat")))
            athlete.last_name_lat, athlete.first_name_lat = last_lat, first_lat
            athlete.department = _clean(cell(row, "department"))
            athlete.coaches_text = _clean(cell(row, "coaches"))
            merged[athlete.key] = existing = athlete
            affiliations[athlete.key] = Counter()
        elif existing.sex != sex:
            warnings.append(f"строка {row_no}: {name}: другой пол, чем в строке {existing.rows[0]}")

        existing.rows.append(row_no)
        affiliations[athlete.key][affiliation] += 1
        discipline = _discipline_key(cell(row, "discipline"))
        if discipline and discipline != RELAY and discipline not in existing.disciplines:
            existing.disciplines.append(discipline)
        if not existing.coaches_text:
            existing.coaches_text = _clean(cell(row, "coaches"))

    for key, athlete in merged.items():
        counter = affiliations[key]
        # Самая частая принадлежность, при равенстве та, что встретилась раньше
        chosen = counter.most_common(1)[0][0]
        if len(counter) > 1:
            variants = ", ".join(counter)
            warnings.append(
                f"{athlete.last_name} {athlete.first_name}: разная принадлежность ({variants}), взята «{chosen}»"
            )
        try:
            athlete.region, athlete.region2 = split_affiliation(chosen)
        except ValueError as exc:
            warnings.append(f"{athlete.last_name} {athlete.first_name}: {exc}")
            athlete.region, athlete.region2 = chosen, None

    by_name = Counter((a.last_name.lower(), a.first_name.lower()) for a in merged.values())
    for (last, first), count in by_name.items():
        if count > 1:
            warnings.append(f"{last.title()} {first.title()}: {count} разные даты рождения, проверьте дубль")

    return ParseResult(athletes=list(merged.values()), warnings=warnings)


def read_entries_sheet(path: str | Path, sheet: str = "заявки") -> ParseResult:
    import warnings as py_warnings

    import openpyxl

    with py_warnings.catch_warnings():
        py_warnings.simplefilter("ignore")
        wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    try:
        ws = wb[sheet]
        rows = ws.iter_rows(values_only=True)
        header = next(rows)
        return parse_entry_rows(header, list(rows), first_row_number=2)
    finally:
        wb.close()
