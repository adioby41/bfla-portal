"""Соревнование без заявок: участников вносит секретарь (Excel, вставка из таблицы, вручную) или их приносит Lynx.

Под капотом всё та же цепочка, что у заявок: строка заявки (EntryRow) в служебной заявке соревнования, запись забега
(HeatEntry). Поэтому старт, протоколы, онлайн и выгрузка в Lynx работают без изменений.

Спортсмен из базы федерации находится по фамилии, имени, полу и году рождения: его старт попадёт в карточку.
Кого в базе нет, заводим участником без карточки (Athlete.Status.GUEST): в реестр и карточки он не попадает."""

from __future__ import annotations

import csv
import io
import re
from dataclasses import dataclass, field
from datetime import date, timedelta

from django.db import transaction
from django.utils import timezone

from apps.accounts.models import Organization, Region
from apps.accounts.services.regions import guess_region_name
from apps.athletes.models import Athlete
from apps.competitions.models import Competition, CompetitionEvent
from apps.protocols.models import Heat, HeatEntry

from ..models import Entry, EntryRow

SERVICE_ORGANIZATION = "Участники без заявки"
GUEST_REGION = "Без принадлежности"
UNKNOWN_YEAR = 1900               # год рождения не известен (Lynx его не присылает)
FIELD_GROUPS = ("jump_h", "jump_v", "throw")


class ParticipantError(ValueError):
    """Участника нельзя добавить: занятый номер, неизвестный вид. Текст показывается секретарю."""


# --- служебная заявка и участники -----------------------------------------------------------------------------

def service_entry(competition: Competition) -> Entry:
    """Одна служебная заявка на соревнование: в неё идут все участники. Сразу «окончательная», чтобы у секретаря
    были доступны стартовые протоколы."""
    org, _ = Organization.objects.get_or_create(name=SERVICE_ORGANIZATION, defaults={"kind": Organization.Kind.CLUB})
    now = timezone.now()
    entry, _ = Entry.objects.get_or_create(
        competition=competition, organization=org,
        defaults={"status": Entry.Status.ACCEPTED, "submitted_at": now, "final_at": now})
    return entry


def guest_region() -> Region:
    region, _ = Region.objects.get_or_create(name=GUEST_REGION, defaults={"kind": Region.Kind.COUNTRY,
                                                                          "sort_order": 999})
    return region


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "").replace("ё", "е").replace("Ё", "Е")).strip().lower()


def split_name(text: str) -> tuple[str, str]:
    """«Иванов Пётр» → («Иванов», «Пётр»); «ИВАНОВ Пётр Сергеевич» → («Иванов», «Пётр»)."""
    parts = (text or "").replace(",", " ").split()
    if not parts:
        return "", ""
    last = parts[0].capitalize() if parts[0].isupper() and len(parts[0]) > 1 else parts[0]
    return last, parts[1] if len(parts) > 1 else ""


def find_athlete(last: str, first: str, sex: str, year: int | None, birth_date: date | None = None) -> Athlete | None:
    """Спортсмен из базы федерации: фамилия, имя и пол совпали, год тоже, если известен. Только если такой один.
    Если так не нашёлся, но известна полная дата рождения: тот же пол, та же дата и очень похожее ФИО
    (опечатка «Тациеко»/«Тациенко», «София»/«Софья») — тоже только если такой один."""
    if not last:
        return None
    base = Athlete.objects.exclude(status__in=[Athlete.Status.GUEST, Athlete.Status.ARCHIVED])
    query = base.filter(last_name__iexact=last, sex=sex)
    candidates = [a for a in query if _norm(a.first_name) == _norm(first)] if first else list(query)
    if year:
        candidates = [a for a in candidates if a.birth_date.year == year]
    if len(candidates) == 1:
        return candidates[0]
    if candidates or birth_date is None or not first:
        return None
    from difflib import SequenceMatcher

    from apps.athletes.services.new_athletes import SIMILAR_RATIO, norm

    me = norm(last) + norm(first)
    similar = [a for a in base.filter(birth_date=birth_date, sex=sex)
               if SequenceMatcher(None, norm(a.last_name) + norm(a.first_name), me).ratio() >= SIMILAR_RATIO]
    return similar[0] if len(similar) == 1 else None


def region_for_team(team: str) -> Region:
    """Принадлежность участника без карточки по команде или городу («Пинск БОЦСДЮШОР» → Брестская).
    Не поняли или иностранец — «Без принадлежности» (разряд РБ ему не ставится)."""
    name = guess_region_name(team)
    region = Region.objects.filter(name=name).first() if name else None
    return region or guest_region()


def get_athlete(last: str, first: str, sex: str, year: int | None = None,
                birth_date: date | None = None, team: str = "") -> tuple[Athlete, bool]:
    """Спортсмен из базы или участник без карточки (новый или уже заведённый раньше). Второе значение: из базы ли.
    Участнику без карточки принадлежность ставится по команде (team), если её удалось понять."""
    year = year or (birth_date.year if birth_date else None)
    found = find_athlete(last, first, sex, year, birth_date)
    if found is not None:
        return found, True
    guests = Athlete.objects.filter(status=Athlete.Status.GUEST, last_name__iexact=last, sex=sex)
    for guest in guests:
        if _norm(guest.first_name) == _norm(first) and (not year or guest.birth_year in (None, year)):
            changed = []
            if year and guest.birth_year is None:
                guest.birth_date = birth_date or date(year, 1, 1)
                changed.append("birth_date")
            if team and (guest.region_id is None or guest.region.name == GUEST_REGION):
                region = region_for_team(team)
                if region.name != GUEST_REGION:
                    guest.region = region
                    changed.append("region")
            if changed:
                guest.save(update_fields=changed)
            return guest, False
    guest = Athlete.objects.create(
        last_name=last, first_name=first, sex=sex, status=Athlete.Status.GUEST, region=region_for_team(team),
        birth_date=birth_date or date(year or UNKNOWN_YEAR, 1, 1))
    return guest, False


def relay_team(name: str, event: CompetitionEvent) -> Athlete:
    """Эстафета без заявок идёт как личный бег: участник это команда («Брестская 1», «СДЮШОР-3»).
    Команда заводится участником без карточки с названием вместо фамилии; в базу её не переносят."""
    name = " ".join((name or "").split())[:100]
    sex = event.sex if event.sex in ("M", "F") else "M"
    team = Athlete.objects.filter(status=Athlete.Status.GUEST, last_name=name, first_name="", sex=sex).first()
    if team is None:
        team = Athlete.objects.create(last_name=name, first_name="", sex=sex, status=Athlete.Status.GUEST,
                                      region=guest_region(), birth_date=date(UNKNOWN_YEAR, 1, 1))
    return team


def is_relay(event: CompetitionEvent) -> bool:
    return event.discipline.group == "relay"


def _taken_bib(competition: Competition, bib: int, athlete: Athlete) -> EntryRow | None:
    return (EntryRow.entered(competition).filter(bib=bib).exclude(athlete=athlete)
            .select_related("athlete").first())


def default_round(event: CompetitionEvent) -> int:
    return Heat.Round.HEATS if event.multi_round else Heat.Round.FINAL


def _heat(event: CompetitionEvent, round_no: int, number: int) -> Heat:
    heat = Heat.objects.filter(event=event, round=round_no, number=number).first()
    if heat is None:
        start_at = (event.start_at + timedelta(minutes=event.heat_interval * (number - 1))
                    if event.start_at else None)
        heat = Heat.objects.create(event=event, round=round_no, number=number, start_at=start_at)
    return heat


@transaction.atomic
def add_participant(event: CompetitionEvent, athlete: Athlete, *, team: str = "", bib: int | None = None,
                    heat: int | None = None, lane: int | None = None, round_no: int | None = None) -> EntryRow:
    """Участник в виде: строка заявки и, если известен забег (или это технический вид), место в забеге.

    Бег без номера забега остаётся без забега: забеги и дорожки делает «Сформировать старт».
    Номер один на спортсмена во всех видах соревнования."""
    competition = event.competition
    if athlete.sex != event.sex and event.sex != "X":
        raise ParticipantError(f"{athlete.full_name}: вид «{event.short_label}» для другого пола")
    others = EntryRow.entered(competition).filter(athlete=athlete)
    if bib is not None:
        clash = _taken_bib(competition, bib, athlete)
        if clash is not None:
            raise ParticipantError(f"№ {bib} уже у {clash.athlete.full_name}")
    else:
        bib = next((r.bib for r in others if r.bib), None)
    team = (team or "").strip()[:120] or next((r.team for r in others if r.team), "")
    row = others.filter(event=event).first()
    if row is None:
        row = EntryRow.objects.create(entry=service_entry(competition), athlete=athlete, event=event,
                                      participation=EntryRow.Participation.PERSONAL, status=EntryRow.Status.PENDING,
                                      bib=bib, team=team)
    else:
        changed = [name for name, value in (("bib", bib), ("team", team)) if value and getattr(row, name) != value]
        for name in changed:
            setattr(row, name, bib if name == "bib" else team)
        if changed:
            row.save(update_fields=changed)
    if bib is not None:
        others.filter(bib__isnull=True).update(bib=bib)        # тот же номер во всех видах спортсмена
    if team:
        others.filter(team="").update(team=team)
    place_in_heat(event, row, heat=heat, lane=lane, round_no=round_no)
    if competition.start_published_at is None:
        # без заявок стартовые видны сразу, как появились участники
        competition.start_published_at = timezone.now()
        competition.save(update_fields=["start_published_at"])
    return row


def place_in_heat(event: CompetitionEvent, row: EntryRow, *, heat: int | None = None, lane: int | None = None,
                  round_no: int | None = None) -> HeatEntry | None:
    rounds = list(event.heats.values_list("round", flat=True))
    if round_no is None:
        round_no = max(rounds) if rounds else default_round(event)
    if heat is None:
        last = event.heats.filter(round=round_no).order_by("-number").first()
        if last is not None:
            heat = last.number                     # в последний забег (поток) круга
        elif event.discipline.group in FIELD_GROUPS:
            heat = 1                               # технический вид: один поток
        else:
            return None                            # бег: забеги сделает «Сформировать старт»
    target = _heat(event, round_no, heat)
    existing = HeatEntry.objects.filter(heat__event=event, heat__round=round_no, entry_row=row).first()
    if existing is not None:
        if existing.heat_id != target.pk or (lane and existing.position != lane):
            existing.heat = target
            existing.position = lane or _next_position(target)
            existing.save(update_fields=["heat", "position"])
        return existing
    return HeatEntry.objects.create(heat=target, entry_row=row, athlete_id=row.athlete_id,
                                    position=lane or _next_position(target))


def _next_position(heat: Heat) -> int:
    return max(heat.entries.values_list("position", flat=True), default=0) + 1


@transaction.atomic
def remove_participant(row: EntryRow) -> None:
    """Убирает участника из вида вместе с местом в забеге. Нельзя, если у него уже есть результат."""
    items = HeatEntry.objects.filter(entry_row=row)
    if any(i.result_value is not None or i.status or i.attempts for i in items):
        raise ParticipantError(f"У {row.athlete.full_name} уже есть результат: сначала сотрите его")
    items.delete()
    row.delete()


# --- из Lynx ---------------------------------------------------------------------------------------------------

def athlete_by_bib(competition: Competition, bib: int) -> tuple[Athlete | None, str]:
    row = EntryRow.entered(competition).filter(bib=bib).select_related("athlete").first()
    return (row.athlete, row.team) if row else (None, "")


def sync_from_lynx(event: CompetitionEvent | None, round_no: int, heat_no: int | None,
                   rows: list[dict]) -> int:
    """Соревнование без заявок: участники, которых прислал Lynx (бег — забег целиком, техника — попытка),
    добавляются в вид, если их ещё нет. Спортсмен узнаётся по номеру, иначе по имени. Возвращает число новых."""
    if event is None or not event.competition.is_open_mode:
        return 0
    competition = event.competition
    added = 0
    present = set(HeatEntry.objects.filter(heat__event=event, heat__round=round_no)
                  .values_list("entry_row__bib", flat=True))
    for r in rows:
        bib = r.get("bib")
        if not bib or bib in present:
            continue
        athlete, team = athlete_by_bib(competition, bib)
        if athlete is None and is_relay(event):
            if not (r.get("name") or "").strip():
                continue
            athlete = relay_team(r["name"], event)
        elif athlete is None:
            last, first = split_name(r.get("name", ""))
            if not last:
                continue
            athlete, _ = get_athlete(last, first, event.sex if event.sex in ("M", "F") else "M",
                                     team=r.get("team") or "")
        try:
            add_participant(event, athlete, team=r.get("team") or team, bib=bib, heat=heat_no or 1,
                            lane=r.get("lane") or None, round_no=round_no)
        except ParticipantError:
            continue                          # номер у другого человека: Lynx покажет его как есть
        present.add(bib)
        added += 1
    return added


def lynx_field_round(event: CompetitionEvent, lynx_round: int | None) -> int:
    """Круг для попыток FieldLynx: в виде с одним кругом единственный круг вида, иначе круг из Lynx."""
    if not event.multi_round:
        rounds = list(event.heats.values_list("round", flat=True))
        return max(rounds) if rounds else default_round(event)
    return lynx_round or Heat.Round.HEATS


# --- импорт из Excel и вставки --------------------------------------------------------------------------------

COLUMNS = {
    "event": ("вид", "дисциплина"),
    "sex": ("пол",),
    "group": ("группа", "возраст"),
    "heat": ("забег", "поток", "группа забега"),
    "lane": ("дорожка", "дор", "порядок", "очередь"),
    "bib": ("№", "номер", "нагр", "bib"),
    "name": ("фио", "спортсмен", "участник"),
    "last": ("фамилия",),
    "first": ("имя",),
    "year": ("год", "г.р", "гр", "дата рожд", "д.р"),
    "team": ("команда", "принадлежность", "клуб", "регион", "область", "организация", "город"),
}
TEMPLATE_HEADER = ["Вид", "Пол", "Забег", "Дорожка", "№", "Фамилия", "Имя", "Год", "Команда"]


@dataclass
class ImportReport:
    added: int = 0
    from_db: int = 0
    guests: int = 0
    problems: list[str] = field(default_factory=list)


def _column(header: str) -> str | None:
    text = _norm(header).rstrip(".:")
    if text in ("№", "n", "no"):
        return "bib"
    for key in ("heat", "group", "event", "sex", "lane", "bib", "name", "last", "first", "year", "team"):
        if any(text == word or text.startswith(word) for word in COLUMNS[key]):
            return key
    return None


def read_table(text: str = "", content: bytes | None = None) -> list[list[str]]:
    """Строки таблицы: из файла Excel или из текста, вставленного из таблицы (табуляция, ; или ,)."""
    if content:
        from apps.accounts.uploads import open_workbook

        try:
            sheet = open_workbook(content, read_only=True, data_only=True).worksheets[0]
        except Exception as exc:  # noqa: BLE001 — не Excel
            raise ParticipantError("Не удалось прочитать файл: нужен Excel (.xlsx)") from exc
        rows = []
        for values in sheet.iter_rows(values_only=True):
            cells = ["" if v is None else (f"{v:%d.%m.%Y}" if hasattr(v, "strftime") else
                                           str(int(v)) if isinstance(v, float) and v.is_integer() else str(v))
                     for v in values]
            if any(c.strip() for c in cells):
                rows.append([c.strip() for c in cells])
        return rows
    lines = [line for line in (text or "").splitlines() if line.strip()]
    if not lines:
        return []
    sample = lines[0]
    delimiter = "\t" if "\t" in sample else ";" if ";" in sample else ","
    return [[c.strip() for c in row] for row in csv.reader(lines, delimiter=delimiter)]


def _sex(text: str) -> str | None:
    t = _norm(text)
    if t[:1] in ("м", "m"):
        return "M"
    if t[:1] in ("ж", "f", "w"):
        return "F"
    return None


def _year(text: str) -> tuple[int | None, date | None]:
    text = (text or "").strip()
    m = re.fullmatch(r"(\d{1,2})[./-](\d{1,2})[./-](\d{4})", text)
    if m:
        try:
            d = date(int(m.group(3)), int(m.group(2)), int(m.group(1)))
            return d.year, d
        except ValueError:
            return None, None
    m = re.fullmatch(r"(\d{4})", text)
    if m and 1920 <= int(m.group(1)) <= timezone.localdate().year:
        return int(m.group(1)), None
    return None, None


def _int(text: str) -> int | None:
    text = (text or "").strip()
    return int(text) if text.isdecimal() and len(text) <= 6 and int(text) > 0 else None


def event_lookup(competition: Competition) -> dict[str, list[CompetitionEvent]]:
    """Как можно назвать вид в таблице: «60 м М», «60 м М U18», «60 м» (с колонкой пола), короткое имя из Excel."""
    names: dict[str, list[CompetitionEvent]] = {}
    for event in competition.events.select_related("discipline", "age_group"):
        d = event.discipline
        for label in {event.short_label, event.full_label, d.name, d.short_name,
                      f"{d.name} {event.sex_label}", f"{d.short_name} {event.sex_label}"}:
            if label and label.strip():
                names.setdefault(_norm(label), []).append(event)
    return names


def find_event(lookup: dict, name: str, sex: str | None, group: str) -> CompetitionEvent | None:
    candidates = list(dict.fromkeys(lookup.get(_norm(name), [])))
    if sex:
        candidates = [e for e in candidates if e.sex in (sex, "X")]
    if group:
        g = _norm(group)
        narrowed = [e for e in candidates if _norm(e.age_group.category) == g
                    or _norm(e.age_group.get_category_display()) == g]
        candidates = narrowed or candidates
    return candidates[0] if len(candidates) == 1 else None


def import_rows(competition: Competition, table: list[list[str]]) -> ImportReport:
    """Первая строка таблицы: заголовки. Нужны вид и фамилия (или ФИО). Строки с ошибками пропускаются,
    остальные добавляются; ошибки по номерам строк в отчёте."""
    report = ImportReport()
    if not table:
        report.problems.append("Таблица пустая.")
        return report
    header = {}
    for n, title in enumerate(table[0]):
        key = _column(title)
        if key and key not in header:
            header[key] = n
    if "event" not in header or not ({"last", "name"} & header.keys()):
        report.problems.append("В первой строке нужны заголовки: как минимум «Вид» и «Фамилия» (или «ФИО»). "
                               "Пример: " + ", ".join(TEMPLATE_HEADER))
        return report
    lookup = event_lookup(competition)
    touched: set[int] = set()
    for line_no, cells in enumerate(table[1:], start=2):
        def cell(key: str) -> str:
            n = header.get(key)
            return cells[n].strip() if n is not None and n < len(cells) else ""

        if "last" in header:
            last, first = cell("last"), cell("first")
            if not first and " " in last:
                last, first = split_name(last)
        else:
            last, first = split_name(cell("name"))
        if not last and not cell("event"):
            continue
        sex = _sex(cell("sex"))
        event = find_event(lookup, cell("event"), sex, cell("group"))
        relay = event is not None and is_relay(event)
        if relay:
            # эстафета: в строке команда — в колонке ФИО (Фамилия) или в колонке «Команда»
            team_name = " ".join(p for p in (last, first) if p) or cell("team")
            problems = [] if team_name else ["нет названия команды"]
            if not problems:
                try:
                    add_participant(event, relay_team(team_name, event), bib=_int(cell("bib")),
                                    heat=_int(cell("heat")), lane=_int(cell("lane")))
                except ParticipantError as exc:
                    problems.append(str(exc))
            if problems:
                report.problems.append(f"Строка {line_no}: " + "; ".join(problems))
            else:
                touched.add(event.pk)
                report.added += 1
                report.guests += 1
            continue
        problems = []
        if not last:
            problems.append("нет фамилии")
        if event is None:
            problems.append(f"вид «{cell('event')}» не найден в программе"
                            + ("" if sex else " (укажите пол в колонке «Пол» или в названии: «60 м М»)"))
        year, birth = _year(cell("year"))
        if cell("year") and year is None:
            problems.append(f"год рождения «{cell('year')}» не понят")
        if problems:
            report.problems.append(f"Строка {line_no}: " + "; ".join(problems))
            continue
        athlete, from_db = get_athlete(last, first, event.sex if event.sex in ("M", "F") else (sex or "M"),
                                       year, birth, team=cell("team"))
        try:
            add_participant(event, athlete, team=cell("team"), bib=_int(cell("bib")), heat=_int(cell("heat")),
                            lane=_int(cell("lane")))
        except ParticipantError as exc:
            report.problems.append(f"Строка {line_no}: {exc}")
            continue
        touched.add(event.pk)
        report.added += 1
        if from_db:
            report.from_db += 1
        else:
            report.guests += 1
    for event in CompetitionEvent.objects.filter(pk__in=touched):
        normalize_rounds(event)
    return report


def normalize_rounds(event: CompetitionEvent) -> None:
    """Вид с одним кругом: один забег это финал, несколько забегов это забеги (как у «Сформировать старт»).
    Только пока результатов нет."""
    if event.multi_round:
        return
    heats = list(event.heats.prefetch_related("entries"))
    if not heats or len({h.round for h in heats}) > 1:
        return
    if any(i.result_value is not None or i.status or i.attempts for h in heats for i in h.entries.all()):
        return
    if event.discipline.group in FIELD_GROUPS:
        wanted = Heat.Round.FINAL
    else:
        wanted = Heat.Round.HEATS if len(heats) > 1 else Heat.Round.FINAL
    for heat in heats:
        if heat.round != wanted:
            heat.round = wanted
            heat.save(update_fields=["round"])


def template_xlsx(competition: Competition) -> bytes:
    from openpyxl import Workbook

    book = Workbook()
    sheet = book.active
    sheet.title = "Участники"
    sheet.append(TEMPLATE_HEADER)
    event = competition.events.select_related("discipline").first()
    name = event.discipline.name if event else "60 м"
    sex = event.sex_label if event else "М"
    sheet.append([name, sex, 1, 3, 101, "Иванов", "Пётр", 2007, "Брестская"])
    sheet.append([name, sex, 1, 4, 102, "Петров", "Иван", 2006, "СДЮШОР-3"])
    for col, width in zip("ABCDEFGHI", (24, 6, 8, 9, 7, 18, 14, 7, 24)):
        sheet.column_dimensions[col].width = width
    names = book.create_sheet("Виды программы")
    names.append(["Как писать вид", "Пол", "Группа"])
    for e in competition.events.select_related("discipline", "age_group"):
        names.append([e.discipline.name, e.sex_label, e.age_group.get_category_display()])
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()


# --- стартовые протоколы из Lynx (lynx.evt) --------------------------------------------------------------------

@dataclass
class EvtReport:
    heats: int = 0
    added: int = 0
    numbered: list[str] = field(default_factory=list)
    problems: list[str] = field(default_factory=list)


def import_evt(competition: Competition, content: bytes) -> EvtReport:
    """Стартовые протоколы из Lynx: забеги и потоки с дорожками (порядком), номерами, ФИО, командой и датой рождения.

    Вид находится по номеру Lynx, иначе по названию (как в lynx.evt портала или в программе); найденному по названию
    номер Lynx записывается. Круг и номер забега берутся из файла, поэтому результаты из Lynx потом ложатся в эти
    же забеги. Участники, которых нет в файле, не удаляются: повторная загрузка только добавляет и переставляет."""
    from apps.lynx.services import evt as evt_format
    from apps.protocols.services.naming import event_titles

    report = EvtReport()
    try:
        heats = evt_format.parse_evt(evt_format.decode(content))
    except Exception:  # noqa: BLE001 — не текст
        heats = []
    if not heats:
        report.problems.append("В файле не нашлось ни одного забега: нужен lynx.evt (строки «вид,круг,забег,название»).")
        return report
    events = list(competition.events.select_related("discipline", "age_group"))
    by_number = {e.lynx_number: e for e in events if e.lynx_number}
    by_name = event_lookup(competition)
    for e in events:
        by_name.setdefault(_norm(event_titles(e)[1]), []).append(e)
    for parsed in heats:
        event = by_number.get(parsed.event_number)
        if event is None:
            found = list(dict.fromkeys(by_name.get(_norm(parsed.name), [])))
            event = found[0] if len(found) == 1 and not found[0].lynx_number else None
            if event is None:
                report.problems.append(f"Вид Lynx № {parsed.event_number} «{parsed.name}» не найден в программе: "
                                       "впишите этот номер нужному виду в «Номерах видов Lynx» и загрузите снова.")
                continue
            if parsed.event_number in by_number:
                report.problems.append(f"Номер Lynx {parsed.event_number} уже у другого вида.")
                continue
            event.lynx_number = parsed.event_number
            event.save(update_fields=["lynx_number"])
            by_number[parsed.event_number] = event
            report.numbered.append(f"{event.short_label} → {parsed.event_number}")
        heat = _heat(event, parsed.round, parsed.heat)
        if parsed.start and heat.start_at is None:
            heat.start_at = timezone.make_aware(parsed.start) if timezone.is_naive(parsed.start) else parsed.start
            heat.save(update_fields=["start_at"])
        report.heats += 1
        sex = event.sex if event.sex in ("M", "F") else "M"
        for a in parsed.athletes:
            athlete, _ = (athlete_by_bib(competition, a.bib) if a.bib else (None, ""))
            if athlete is None and is_relay(event):
                athlete = relay_team(" ".join(p for p in (a.last_name, a.first_name) if p), event)
                a.affiliation = ""
            if athlete is None:
                athlete, _ = get_athlete(a.last_name, a.first_name, sex,
                                         a.birth_date.year if a.birth_date else None, a.birth_date, team=a.affiliation)
            try:
                add_participant(event, athlete, team=a.affiliation, bib=a.bib, heat=parsed.heat,
                                lane=a.position or None, round_no=parsed.round)
            except ParticipantError as exc:
                report.problems.append(f"{parsed.name}, забег {parsed.heat}: {exc}")
                continue
            report.added += 1
    return report
