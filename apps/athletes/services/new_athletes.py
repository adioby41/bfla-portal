"""Новые спортсмены от представителей команд: проверка по базе на дубли, заявка, решение администратора.

Представитель добавляет спортсмена через сайт или файл Excel. Заявка проверяется по текущей базе:
- точное совпадение (та же фамилия, имя и дата рождения): заявка не создаётся, спортсмен уже в базе;
- похожий (та же дата рождения и близкое имя, либо то же имя с другой датой): заявка уходит администратору с пометкой;
- новый: заявка уходит администратору.
Спортсмен появляется в базе только после решения администратора федерации."""

from __future__ import annotations

import re
from dataclasses import dataclass
from difflib import SequenceMatcher
from io import BytesIO

from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from apps.accounts.models import Region

from ..models import Athlete, NewAthleteRequest, SportsSchool
from . import bulk_import
from .athletes_db import link_coaches

FILE_HEADER = ["Фамилия", "Имя", "Отчество", "Фамилия латиницей", "Имя латиницей", "Пол", "Дата рождения", "Регион",
               "Учреждение", "Тренеры"]
SIMILAR_RATIO = 0.82


def norm(text: str) -> str:
    """ФИО без регистра, пробелов и различий е/ё."""
    return re.sub(r"[^a-zа-я0-9]", "", (text or "").casefold().replace("ё", "е"))


@dataclass
class Match:
    kind: str                   # exact | similar
    athlete: Athlete
    note: str


def find_matches(last_name: str, first_name: str, birth_date) -> list[Match]:
    """Совпадения с базой: точные и похожие, самые сильные первыми."""
    last, first = norm(last_name), norm(first_name)
    if not last:
        return []
    prefix = (last_name.strip()[:3] or "-")
    candidates = Athlete.objects.filter(Q(birth_date=birth_date) | Q(last_name__istartswith=prefix)
                                        | Q(last_name__istartswith=prefix.capitalize())).select_related("region")
    out: list[Match] = []
    for a in candidates:
        a_last, a_first = norm(a.last_name), norm(a.first_name)
        same_date = a.birth_date == birth_date
        if same_date and ((a_last, a_first) == (last, first) or (a_last, a_first) == (first, last)):
            out.append(Match("exact", a, "то же ФИО и дата рождения"))
        elif (a_last, a_first) == (last, first):
            out.append(Match("similar", a, f"то же ФИО, но другая дата рождения ({a.birth_date:%d.%m.%Y})"))
        elif same_date and SequenceMatcher(None, a_last + a_first, last + first).ratio() >= SIMILAR_RATIO:
            out.append(Match("similar", a, "та же дата рождения и очень похожее имя"))
    out.sort(key=lambda m: (m.kind != "exact", m.athlete.last_name))
    return out


@dataclass
class SubmitResult:
    status: str                         # created | exists | requested | invalid
    request: NewAthleteRequest | None = None
    athlete: Athlete | None = None
    note: str = ""


def submit(organization, user, data: dict, source: str = "site") -> SubmitResult:
    """Новая заявка на спортсмена. data: поля Athlete (last_name, first_name, birth_date, sex, region, ...)."""
    matches = find_matches(data["last_name"], data["first_name"], data["birth_date"])
    exact = next((m for m in matches if m.kind == "exact"), None)
    if exact is not None:
        return SubmitResult("exists", athlete=exact.athlete, note=exact.note)
    key = (norm(data["last_name"]), norm(data["first_name"]), data["birth_date"])
    for pending in NewAthleteRequest.objects.filter(status=NewAthleteRequest.Status.PENDING,
                                                    birth_date=data["birth_date"]):
        if (norm(pending.last_name), norm(pending.first_name), pending.birth_date) == key:
            return SubmitResult("requested", request=pending, note="такая заявка уже ждёт решения")
    similar = next((m for m in matches if m.kind == "similar"), None)
    req = NewAthleteRequest.objects.create(
        organization=organization, submitted_by=user, source=source,
        last_name=data["last_name"].strip(), first_name=data["first_name"].strip(),
        middle_name=(data.get("middle_name") or "").strip(),
        last_name_lat=(data.get("last_name_lat") or "").strip(), first_name_lat=(data.get("first_name_lat") or "").strip(),
        sex=data["sex"], birth_date=data["birth_date"], region=data["region"], school=data.get("school"),
        coaches_text=(data.get("coaches_text") or "")[:255], comment=(data.get("comment") or "")[:500],
        possible_duplicate=similar.athlete if similar else None, duplicate_note=similar.note if similar else "")
    return SubmitResult("created", request=req, note=similar.note if similar else "")


@transaction.atomic
def approve(req: NewAthleteRequest, reviewer, comment: str = "", action: str = "create") -> Athlete:
    """action: create (создать нового) или existing (это уже есть в базе: связать с найденным)."""
    if req.status != NewAthleteRequest.Status.PENDING:
        raise ValueError("заявка уже обработана")
    athlete = None
    exact = next((m for m in find_matches(req.last_name, req.first_name, req.birth_date) if m.kind == "exact"), None)
    if exact is not None:                                    # за время ожидания спортсмен появился в базе
        athlete, comment = exact.athlete, (comment + " Спортсмен уже есть в базе." if comment else "Спортсмен уже есть в базе.")
    elif action == "existing" and req.possible_duplicate_id:
        athlete = req.possible_duplicate
    if athlete is None:
        athlete = Athlete.objects.create(
            last_name=req.last_name, first_name=req.first_name, middle_name=req.middle_name,
            last_name_lat=req.last_name_lat, first_name_lat=req.first_name_lat, sex=req.sex,
            birth_date=req.birth_date, region=req.region, school=req.school, coaches_text=req.coaches_text)
        link_coaches(athlete)
    req.status = NewAthleteRequest.Status.ACCEPTED
    req.created_athlete = athlete
    req.review_comment, req.reviewed_by, req.reviewed_at = comment.strip()[:255], reviewer, timezone.now()
    req.save()
    return athlete


def reject(req: NewAthleteRequest, reviewer, comment: str = "") -> None:
    req.status = NewAthleteRequest.Status.REJECTED
    req.review_comment, req.reviewed_by, req.reviewed_at = comment.strip()[:255], reviewer, timezone.now()
    req.save()


# --- файл Excel -----------------------------------------------------------------------------------------

def template_file() -> bytes:
    return bulk_import.template(FILE_HEADER, ["Иванов", "Иван", "Иванович", "Ivanov", "Ivan", "м", "15.05.2008", "",
                                              "", "Петров П.П."], {"F": ["м", "ж"]})


def parse_file(content: bytes, organization) -> tuple[list[dict], list[str]]:
    """Строки файла → данные для заявок и ошибки с номерами строк. Регион пустой: регион организации."""
    regions = {bulk_import._norm(r.name): r for r in Region.objects.all()}
    schools = {bulk_import._norm(s.name): s for s in SportsSchool.objects.all()}
    rows, errors = [], []
    for idx, raw in bulk_import._rows(content, FILE_HEADER, optional_tail=3):
        problems = []
        last, first = bulk_import._text(raw["Фамилия"]), bulk_import._text(raw["Имя"])
        sex = bulk_import.SEX.get(bulk_import._text(raw["Пол"]).lower())
        birth = bulk_import._date(raw["Дата рождения"])
        region_name = bulk_import._text(raw["Регион"])
        region = regions.get(bulk_import._norm(region_name)) if region_name else organization.region
        school_name = bulk_import._text(raw["Учреждение"])
        school = schools.get(bulk_import._norm(school_name)) if school_name else None
        if not last or not first:
            problems.append("нужны фамилия и имя")
        if sex is None:
            problems.append("пол м или ж")
        if birth is None:
            problems.append("дата рождения дд.мм.гггг")
        if region is None:
            problems.append("регион не найден" if region_name else "укажите регион")
        if school_name and school is None:
            problems.append(f"учреждения «{school_name}» нет в справочнике")
        if problems:
            errors.append(f"Строка {idx}: " + "; ".join(problems))
            continue
        rows.append({"last_name": last, "first_name": first, "middle_name": bulk_import._text(raw["Отчество"]),
                     "last_name_lat": bulk_import._text(raw["Фамилия латиницей"]).title(),
                     "first_name_lat": bulk_import._text(raw["Имя латиницей"]), "sex": sex, "birth_date": birth,
                     "region": region, "school": school, "coaches_text": bulk_import._text(raw["Тренеры"]),
                     "line": idx})
    return rows, errors
