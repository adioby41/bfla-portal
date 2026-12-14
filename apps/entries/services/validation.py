"""Проверки заявки. Чистые функции без базы: на входе простые структуры, на выходе список замечаний.

Красное (error) блокирует отправку, жёлтое (warning) только предупреждает.
"""

import re
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal, InvalidOperation

from apps.athletes.services.documents import document_valid_on

K, L, VK = "k", "l", "vk"
PARTICIPATION_LABELS = {K: "к", L: "л", VK: "в/к"}

ERROR, WARNING = "error", "warning"

# Возрастные категории по возрасту в год соревнования (World Athletics)
CATEGORIES = ["U14", "U16", "U18", "U20", "U23", "SEN"]
CATEGORY_MAX_AGE = {"U14": 13, "U16": 15, "U18": 17, "U20": 19, "U23": 22}
CATEGORY_LABELS = {"U14": "U14", "U16": "U16", "U18": "U18", "U20": "U20", "U23": "U23", "SEN": "Взрослые"}

FOREIGN_ANTIDOPING = {"adel", "irunclean", "rusada", "nada"}


@dataclass(frozen=True)
class AgeGroupInfo:
    code: str
    birth_year_from: int | None = None
    birth_year_to: int | None = None

    @property
    def label(self) -> str:
        return CATEGORY_LABELS.get(self.code, self.code)


@dataclass
class DocInfo:
    kind: str
    issued_on: date | None
    valid_until: date


@dataclass
class AthleteInfo:
    id: int
    sex: str
    birth_date: date
    status: str = "active"
    is_foreign: bool = False
    has_coach: bool = True
    has_school: bool = True
    documents: list[DocInfo] = field(default_factory=list)
    name: str = ""


@dataclass
class EventInfo:
    id: int
    name: str
    sex: str
    age_group: AgeGroupInfo
    unit: str = "time"
    start: datetime | None = None
    standard: Decimal | None = None
    team_limit: int | None = None
    relay: bool = False
    relay_size: int = 4
    # Шаблон ввода и разумные пределы результата для этой дисциплины
    mask: str = "10.85 или 1:52.30, метры 7.45"
    example: str = ""
    min_value: Decimal | None = None
    max_value: Decimal | None = None


@dataclass
class RowInfo:
    id: int
    athlete_id: int
    event_id: int
    participation: str
    organization_id: int
    seed_result: str = ""
    # Строка добавлена после отправки заявки (после дедлайна это допустимо только как замена)
    new: bool = False
    # Замена: (id заменяемой строки, её дисциплина, её участие)
    replaces: tuple[int, int, str] | None = None
    organization_name: str = ""
    # Личный рекорд в этой дисциплине (заявочный не может быть лучше)
    pb: Decimal | None = None
    pb_text: str = ""
    relay_team: int | None = None
    relay_leg: int | None = None


@dataclass
class CompetitionRules:
    start_date: date
    deadline: datetime
    team_limit: int = 3
    max_team_disciplines: int = 2
    max_team_relays: int = 1
    team_scoring: bool = True
    antidoping_blocks: bool = True
    license_blocks: bool = True
    school_required: bool = False
    # Спартакиада ДЮСШ: «к» только у школ из списка команд соревнования (None — без ограничения)
    team_org_ids: frozenset | None = None


@dataclass
class Issue:
    row_id: int
    level: str
    code: str
    message: str


# --- результат --------------------------------------------------------------

_NUMBER = re.compile(r"^\d+(\.\d+)?$")


def _seconds(text: str) -> Decimal:
    if not _NUMBER.match(text):
        raise ValueError(text)
    return Decimal(text)


def parse_result(text: str, unit: str) -> Decimal:
    """Заявочный результат в число: секунды для бега, метры для прыжков и метаний, очки для многоборий.

    Время: 10.85, 1:52.30, 2:10:05, а также судейская запись 1.52,30 и 31.03,0.
    """
    text = text.strip().replace(" ", "")
    if not text:
        raise ValueError("пустой результат")
    if unit == "points":
        if not text.isdigit():
            raise ValueError(text)
        return Decimal(text)
    if unit == "distance":
        value = _seconds(text.replace(",", "."))
        if value <= 0:
            raise ValueError(text)
        return value

    if ":" in text:
        parts = text.split(":")
    elif "," in text and "." in text:
        # 1.52,30 → минуты.секунды,доли
        minutes, rest = text.split(".", 1)
        parts = [minutes, rest.replace(",", ".")]
    else:
        parts = [text.replace(",", ".")]
    if len(parts) > 3 or not all(parts):
        raise ValueError(text)
    *bigger, seconds = parts
    total = _seconds(seconds)
    if bigger and total >= 60:
        raise ValueError(text)
    if len(bigger) == 2 and (not bigger[1].isdigit() or int(bigger[1]) >= 60):
        raise ValueError(text)
    multiplier = 60
    for part in reversed(bigger):
        if not part.isdigit():
            raise ValueError(text)
        total += int(part) * multiplier
        multiplier *= 60
    return total


# --- возраст ----------------------------------------------------------------


def category_birth_years(code: str, year: int) -> tuple[int | None, int | None]:
    """Годы рождения группы в этом году: U18 в 2026 → (2009, 2010); U14 — до конца (2013, None); взрослые (None, 2003)."""
    if code == "SEN":
        return None, year - CATEGORY_MAX_AGE["U23"] - 1
    if code not in CATEGORY_MAX_AGE:
        return None, None
    idx = CATEGORIES.index(code)
    youngest_age = CATEGORY_MAX_AGE[CATEGORIES[idx - 1]] + 1 if idx else None
    return year - CATEGORY_MAX_AGE[code], (year - youngest_age) if youngest_age is not None else None


def natural_category(birth_date: date, competition_year: int) -> str:
    age = competition_year - birth_date.year
    for code in CATEGORIES[:-1]:
        if age <= CATEGORY_MAX_AGE[code]:
            return code
    return "SEN"


def age_participations(birth_date: date, group: AgeGroupInfo, competition_year: int,
                       team_scoring: bool = True) -> tuple[set[str], str | None]:
    """Какие виды участия доступны спортсмену в группе. В личном соревновании командного «к» нет.

    U14 в U16, U16 в U18, U18 в U20: только лично. Юниоры и молодёжь за команду среди
    молодёжи и взрослых. Старше группы: только вне конкурса.
    """
    allowed, message = _age_participations(birth_date, group, competition_year)
    return (allowed if team_scoring else allowed - {K}), message


def _age_participations(birth_date: date, group: AgeGroupInfo, competition_year: int) -> tuple[set[str], str | None]:
    year = birth_date.year
    lo, hi = group.birth_year_from, group.birth_year_to
    if (lo is not None or hi is not None) and (lo is None or year >= lo) and (hi is None or year <= hi):
        return {K, L, VK}, None

    own = natural_category(birth_date, competition_year)
    if group.code not in CATEGORIES:
        return set(), f"Год рождения не подходит для группы {group.label}"
    own_idx, group_idx = CATEGORIES.index(own), CATEGORIES.index(group.code)
    if own_idx == group_idx and (lo is not None or hi is not None):
        # Организатор сдвинул годы группы: по годам спортсмен вне её, хотя по возрасту WA в ней
        if hi is not None and year > hi:
            own_idx = group_idx - 1
        else:
            own_idx = group_idx + 1
    if own_idx == group_idx:
        return {K, L, VK}, None
    if own_idx > group_idx:
        return {VK}, f"Старше группы {group.label}: только вне конкурса"
    if group.code in ("U23", "SEN") and own in ("U20", "U23"):
        return {K, L, VK}, None
    if group_idx - own_idx == 1:
        return {L}, f"Младше группы {group.label}: только лично"
    return set(), f"Год рождения не подходит для группы {group.label}"


# --- документы ----------------------------------------------------------------


def _doc_issue(athlete: AthleteInfo, kinds: set[str], on: date, title: str, missing: str) -> str | None:
    """Текст проблемы с документом или None, если действующий есть."""
    found = [d for d in athlete.documents if d.kind in kinds]
    if any(document_valid_on(d.issued_on, d.valid_until, on) for d in found):
        return None
    if found:
        last = max(found, key=lambda d: d.valid_until)
        return f"{title} истекла {last.valid_until:%d.%m.%Y}"
    return missing


def check_documents(athlete: AthleteInfo, rules: CompetitionRules, row_id: int) -> list[Issue]:
    on = rules.start_date
    issues = []

    def add(kinds, title, missing, code, blocks=True):
        problem = _doc_issue(athlete, kinds, on, title, missing)
        if problem:
            issues.append(Issue(row_id, ERROR if blocks else WARNING, code, problem))

    if athlete.is_foreign:
        add(FOREIGN_ANTIDOPING, "Антидопинговый сертификат", "Нет антидопингового сертификата", "antidoping",
            rules.antidoping_blocks)
        add({"insurance"}, "Страховка", "Нет страховки", "insurance", False)
    else:
        add({"license"}, "Лицензия БФЛА", "Нет лицензии БФЛА", "license", rules.license_blocks)
        add({"nada"}, "Сертификат НАДА", "Нет сертификата НАДА", "antidoping", rules.antidoping_blocks)
    return issues


RELAY_SIZE = 4
SCHEDULE_GAP_MIN = 20  # старты ближе этого друг к другу: предупреждение, спортсмен может не успеть


def check_relay_squads(rows: list[RowInfo], athletes: dict[int, AthleteInfo], events: dict[int, EventInfo]) -> list[Issue]:
    """Состав эстафетной команды: 4 разных спортсмена, у смешанной 2 мужчины и 2 женщины."""
    squads: dict[tuple[int, int | None], list[RowInfo]] = defaultdict(list)
    for row in rows:
        if events[row.event_id].relay and row.relay_team is not None:  # без номера команды: прежние строки по одному
            squads[(row.event_id, row.relay_team)].append(row)
    issues = []
    for (event_id, _), members in squads.items():
        event = events[event_id]
        ids = {m.athlete_id for m in members}
        problems = []
        size = event.relay_size or RELAY_SIZE
        if len(ids) != size:
            problems.append(f"В эстафете {size} человека, сейчас {len(ids)}")
        elif event.sex == "X":
            men = sum(athletes[i].sex == "M" for i in ids)
            if men != 2:
                problems.append("Смешанная эстафета: 2 мужчины и 2 женщины")
        for problem in problems:
            issues += [Issue(m.id, ERROR, "relay_squad", problem) for m in members]
    return issues


# --- вся заявка ----------------------------------------------------------------


def validate_row(row: RowInfo, athlete: AthleteInfo, event: EventInfo, rules: CompetitionRules, now: datetime,
                 other_rows: list[RowInfo]) -> list[Issue]:
    issues: list[Issue] = []

    def add(level, code, message):
        issues.append(Issue(row.id, level, code, message))

    if event.sex and event.sex != "X" and athlete.sex != event.sex:
        add(ERROR, "sex", "Дисциплина не для этого пола")
    if athlete.status == "disqualified":
        add(ERROR, "disqualified", "Спортсмен не может быть заявлен")

    allowed, message = age_participations(athlete.birth_date, event.age_group, rules.start_date.year,
                                          rules.team_scoring)
    if row.participation == K and not rules.team_scoring:
        add(ERROR, "no_team", "В этом соревновании нет командного зачёта: выберите «лично» или «вне конкурса»")
    elif not allowed:
        add(ERROR, "age", message or f"Год рождения не подходит для группы {event.age_group.label}")
    elif row.participation not in allowed:
        add(ERROR, "age_team" if allowed == {L} else "age_older", message)

    if (row.participation == K and rules.team_scoring and rules.team_org_ids is not None
            and row.organization_id not in rules.team_org_ids):
        add(ERROR, "not_team_school", "В командный зачёт идут только школы из списка команд: выберите «лично»")

    issues += check_documents(athlete, rules, row.id)

    if not athlete.has_coach:
        add(WARNING, "no_coach", "Укажите тренера в карточке спортсмена")
    if not athlete.has_school:
        add(ERROR if rules.school_required else WARNING, "no_school", "Укажите учреждение в карточке спортсмена")

    hint = f"формат {event.mask}" + (f", например {event.example}" if event.example else "")
    if event.relay:
        pass  # у эстафеты результат один на команду, в заявке его нет
    elif not row.seed_result.strip():
        add(ERROR, "result_missing", f"Укажите заявочный результат: {hint}")
    else:
        try:
            value = parse_result(row.seed_result, event.unit)
        except ValueError:
            add(ERROR, "result_format", f"Неверный формат результата: {hint}")
        else:
            too_low = event.min_value is not None and value < event.min_value
            too_high = event.max_value is not None and value > event.max_value
            if too_low or too_high:
                add(ERROR, "result_range", f"Проверьте результат: {hint}")
            elif row.pb is not None and (value < row.pb if event.unit == "time" else value > row.pb):
                add(ERROR, "better_than_pb", f"Заявочный результат лучше личного рекорда ({row.pb_text or row.pb})")
            elif event.standard is not None:
                worse = value > event.standard if event.unit == "time" else value < event.standard
                if worse:
                    add(WARNING, "standard", "Результат ниже норматива допуска")

    if now > rules.deadline and row.new:
        closed = f"Приём заявок закрыт {rules.deadline:%d.%m в %H:%M}"
        if row.replaces is None:
            add(ERROR, "deadline", closed)
        elif row.replaces[1] != row.event_id or row.replaces[2] != row.participation:
            add(ERROR, "substitution", "После дедлайна только замена в той же дисциплине")

    for other in other_rows:
        if other.athlete_id == row.athlete_id and other.organization_id != row.organization_id:
            add(ERROR, "other_organization", f"Заявлен от {other.organization_name or 'другой организации'}")
            break
    return issues


def validate_entry(rows: list[RowInfo], athletes: dict[int, AthleteInfo], events: dict[int, EventInfo],
                   rules: CompetitionRules, now: datetime, other_rows: list[RowInfo] = ()) -> list[Issue]:
    """Все замечания по строкам заявки команды. Порядок строк важен: лимит срабатывает на лишних."""
    issues: list[Issue] = []
    seen_pairs: set[tuple[int, int]] = set()
    team_count: dict[int, int] = defaultdict(int)
    athlete_events: dict[int, int] = defaultdict(int)
    athlete_relays: dict[int, int] = defaultdict(int)
    athlete_starts: dict[int, list[EventInfo]] = defaultdict(list)

    for row in rows:
        athlete, event = athletes[row.athlete_id], events[row.event_id]
        issues += validate_row(row, athlete, event, rules, now, other_rows)

        def add(level, code, message):
            issues.append(Issue(row.id, level, code, message))

        pair = (row.athlete_id, row.event_id)
        if pair in seen_pairs:
            add(ERROR, "duplicate_row", "Спортсмен уже заявлен в этой дисциплине")
            continue
        seen_pairs.add(pair)

        if row.participation == K and rules.team_scoring:
            if event.relay:
                athlete_relays[row.athlete_id] += 1
                if athlete_relays[row.athlete_id] > rules.max_team_relays:
                    add(ERROR, "relay_limit", f"В командном зачёте не больше {rules.max_team_relays} эстафет")
            else:
                limit = event.team_limit or rules.team_limit
                team_count[row.event_id] += 1
                if team_count[row.event_id] > limit:
                    add(ERROR, "team_limit", f"В этой дисциплине уже {limit} из {limit}")
                athlete_events[row.athlete_id] += 1
                if athlete_events[row.athlete_id] > rules.max_team_disciplines:
                    add(ERROR, "athlete_limit",
                        f"У спортсмена уже {rules.max_team_disciplines} вида в командном зачёте, этот только лично")

        if event.start is not None:
            for earlier in athlete_starts[row.athlete_id]:
                gap = abs((earlier.start - event.start).total_seconds()) / 60
                if gap == 0:
                    add(WARNING, "schedule", f"{earlier.name} и {event.name} идут одновременно")
                    break
                if gap < SCHEDULE_GAP_MIN:
                    add(WARNING, "schedule", f"{earlier.name} и {event.name} начинаются с разницей {int(gap)} мин")
                    break
            athlete_starts[row.athlete_id].append(event)
    issues += check_relay_squads(rows, athletes, events)
    return issues
