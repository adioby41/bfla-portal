"""Связка базы с чистыми проверками из validation.py."""

from collections import defaultdict
from datetime import date, datetime
from decimal import Decimal, InvalidOperation

from django.db.models import Q
from django.utils import timezone

from apps.accounts.models import Organization, Region
from apps.athletes.models import Athlete
from apps.competitions.models import Competition, CompetitionEvent
from apps.competitions.services.results import format_result, result_spec

from ..models import Entry, EntryRow
from . import validation as v


def organization_athletes(organization: Organization):
    """Спортсмены, которых может заявить организация."""
    qs = Athlete.objects.exclude(status=Athlete.Status.ARCHIVED)
    if organization.kind == Organization.Kind.REGION_TEAM and organization.region_id:
        # Вторая область заявляет спортсмена, пока действует договор
        today = date.today()
        second = Q(region2=organization.region) & (Q(region2_until__isnull=True) | Q(region2_until__gte=today))
        return qs.filter(Q(region=organization.region) | second)
    if organization.kind == Organization.Kind.FOREIGN and organization.region_id:
        return qs.filter(region=organization.region)  # иностранная команда: спортсмены её страны
    if organization.kind == Organization.Kind.SCHOOL and organization.region_id:
        # Спортивная школа на спартакиаде: свои спортсмены и спортсмены области (учащийся УОР или другой школы
        # может выступать за школу, где начинал); один спортсмен — одна заявка
        return qs.filter(Q(school__organization=organization) | Q(school2__organization=organization)
                         | Q(region=organization.region))
    # Клуб или школа: спортсмены их учреждений
    return qs.filter(Q(school__organization=organization) | Q(school2__organization=organization))


def entry_can_team(entry: Entry) -> bool:
    """Может ли заявка заявлять «к». На спартакиаде ДЮСШ — только школы из списка команд соревнования."""
    competition = entry.competition
    if not competition.team_scoring:
        return False
    org_ids = _team_org_ids(competition)
    return org_ids is None or entry.organization_id in org_ids


def rules_for(competition: Competition) -> v.CompetitionRules:
    return v.CompetitionRules(
        start_date=competition.start_date,
        deadline=competition.entries_deadline,
        team_limit=competition.team_limit,
        max_team_disciplines=competition.max_team_disciplines,
        max_team_relays=competition.max_team_relays,
        team_scoring=competition.team_scoring,
        antidoping_blocks=competition.antidoping_blocks,
        license_blocks=competition.license_blocks,
        school_required=competition.school_required,
        team_org_ids=_team_org_ids(competition),
    )


def _team_org_ids(competition) -> frozenset | None:
    if not competition.school_teams:
        return None
    from apps.competitions.services.school_teams import team_org_ids
    return frozenset(team_org_ids(competition))


def age_group_info(group) -> v.AgeGroupInfo:
    return v.AgeGroupInfo(group.category, group.birth_year_from, group.birth_year_to)


def athlete_info(athlete: Athlete) -> v.AthleteInfo:
    return v.AthleteInfo(
        id=athlete.id,
        sex=athlete.sex,
        birth_date=athlete.birth_date,
        status=athlete.status,
        is_foreign=athlete.region.kind == Region.Kind.COUNTRY,
        has_coach=bool(athlete.coaches_text or athlete.coaches.exists()),
        has_school=bool(athlete.school_id),
        documents=[v.DocInfo(d.kind, d.issued_on, d.valid_until) for d in athlete.documents.all()],
        name=athlete.full_name,
    )


def _standard(event: CompetitionEvent) -> Decimal | None:
    if not event.standard:
        return None
    try:
        return v.parse_result(event.standard, event.discipline.unit)
    except ValueError:
        return None


def event_spec(event: CompetitionEvent):
    d = event.discipline
    return result_spec(d.group, d.code, d.distance_m, d.unit)


def event_info(event: CompetitionEvent) -> v.EventInfo:
    spec = event_spec(event)
    return v.EventInfo(
        mask=spec.mask,
        example=spec.example,
        min_value=spec.min_value,
        max_value=spec.max_value,
        id=event.id,
        name=event.short_label,
        sex=event.sex,
        age_group=age_group_info(event.age_group),
        unit=event.discipline.unit,
        start=event.start_at,
        standard=_standard(event),
        team_limit=event.team_limit,
        relay=event.discipline.is_relay,
        relay_size=event.discipline.relay_size,
    )


def season_best(athlete: Athlete, event: CompetitionEvent):
    """SB для заявочного: текущего сезона, а если его нет, прошлого. Шорт-трек отдельные дисциплины."""
    year = event.competition.start_date.year
    bests = {sb.season: sb for sb in athlete.seasonbests.filter(discipline=event.discipline,
                                                                season__in=[year, year - 1])}
    return bests.get(year) or bests.get(year - 1)


def personal_best(athlete: Athlete, event: CompetitionEvent):
    """ЛР не хуже СБ сезона соревнования (ЛР в базе на самом «взрослом» снаряде, СБ может быть лучше на юношеском)."""
    pb = athlete.personalbests.filter(discipline=event.discipline).first()
    sb = athlete.seasonbests.filter(discipline=event.discipline, season=event.competition.start_date.year).first()
    return shown_pb(pb, sb, event.discipline.lower_is_better)


def shown_pb(pb, sb, lower: bool):
    """Лучшее из ЛР и СБ; без ЛР — None (СБ за ЛР не выдаём)."""
    from apps.athletes.services.records import pb_or_sb

    return pb_or_sb(pb, sb, lower, value=lambda b: b.value) if pb is not None else None


def athlete_pb(athlete: Athlete, event: CompetitionEvent, year: int | None = None):
    """То же по уже загруженным personalbests и seasonbests (prefetch). year — сезон соревнования."""
    d, year = event.discipline_id, year or event.competition.start_date.year
    pb = next((p for p in athlete.personalbests.all() if p.discipline_id == d), None)
    sb = next((s for s in athlete.seasonbests.all() if s.discipline_id == d and s.season == year), None)
    return shown_pb(pb, sb, event.discipline.lower_is_better)


def row_info(row: EntryRow) -> v.RowInfo:
    replaces = None
    if row.replaces_id:
        replaces = (row.replaces_id, row.replaces.event_id, row.replaces.participation)
    return v.RowInfo(
        id=row.id,
        athlete_id=row.athlete_id,
        event_id=row.event_id,
        participation=row.participation,
        organization_id=row.entry.organization_id,
        seed_result=row.seed_result,
        # строку после дедлайна секретарь уже принял: срок приёма к ней больше не относится
        new=row.added_after_submit and row.status != row.Status.ACCEPTED,
        replaces=replaces,
        organization_name=row.entry.organization.name,
        pb=getattr(row, "pb_value", None),
        pb_text=getattr(row, "pb_text", ""),
        relay_team=row.relay_team,
        relay_leg=row.relay_leg,
    )


def entry_issues(entry: Entry, now: datetime | None = None) -> dict[int, list[v.Issue]]:
    """Замечания по строкам заявки: {id строки: [замечания]}."""
    rows = list(
        entry.active_rows()
        .select_related("athlete__region", "event__discipline", "event__age_group", "event__competition",
                        "entry__organization", "replaces")
        .prefetch_related("athlete__documents", "athlete__personalbests", "athlete__seasonbests")
    )
    for r in rows:
        pb = athlete_pb(r.athlete, r.event)
        r.pb_value, r.pb_text = (pb.value, pb.result) if pb else (None, "")
    other_rows = [
        row_info(r)
        for r in EntryRow.objects.filter(entry__competition=entry.competition, athlete__in=[r.athlete_id for r in rows])
        .exclude(entry=entry)
        .exclude(entry__status__in=[Entry.Status.WITHDRAWN, Entry.Status.REJECTED])
        .exclude(status__in=EntryRow.NOT_ENTERED)
        .select_related("entry__organization")
    ]
    issues = v.validate_entry(
        rows=[row_info(r) for r in rows],
        athletes={r.athlete_id: athlete_info(r.athlete) for r in rows},
        events={r.event_id: event_info(r.event) for r in rows},
        rules=rules_for(entry.competition),
        now=now or timezone.now(),
        other_rows=other_rows,
    )
    result: dict[int, list[v.Issue]] = defaultdict(list)
    for issue in issues:
        result[issue.row_id].append(issue)
    return result


def has_errors(issues: dict[int, list[v.Issue]]) -> bool:
    return any(i.level == v.ERROR for row in issues.values() for i in row)


def seed_value(text: str, unit: str) -> Decimal | None:
    try:
        return v.parse_result(text, unit) if text.strip() else None
    except (ValueError, InvalidOperation):
        return None


def normalize_seed(text: str, event: CompetitionEvent) -> tuple[str, Decimal | None]:
    """Заявочный результат как в протоколе (1.58,4 → 1:58.40) и числом. Неверный ввод оставляем как есть."""
    text = text.strip()[:20]
    value = seed_value(text, event.discipline.unit)
    if value is None:
        return text, None
    spec = event_spec(event)
    if (spec.min_value is not None and value < spec.min_value) or (spec.max_value is not None and value > spec.max_value):
        return text, None
    return format_result(value, event.discipline.unit, spec), value


def athlete_events(athlete: Athlete, competition: Competition) -> list[tuple[CompetitionEvent, set[str], str | None]]:
    """Виды программы, доступные спортсмену по полу и возрасту, с разрешённым участием."""
    result = []
    events = competition.events.filter(sex=athlete.sex).select_related("discipline", "age_group")
    for event in events:
        allowed, message = v.age_participations(athlete.birth_date, age_group_info(event.age_group),
                                                competition.start_date.year, competition.team_scoring)
        result.append((event, allowed, message))
    return result


def suggest_participation(allowed: set[str], team_full: bool) -> str:
    """Участие по умолчанию: команда, если можно и есть место, иначе лично, иначе вне конкурса."""
    if v.K in allowed and not team_full:
        return v.K
    if v.L in allowed:
        return v.L
    return v.VK


def team_counts(entry: Entry) -> dict[int, int]:
    """Сколько «к» уже заявлено в каждом виде (эстафеты не считаются)."""
    counts: dict[int, int] = defaultdict(int)
    for row in entry.active_rows().filter(participation=v.K).select_related("event__discipline"):
        if not row.event.discipline.is_relay:
            counts[row.event_id] += 1
    return counts
