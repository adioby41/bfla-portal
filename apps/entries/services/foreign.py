"""Заявка иностранного спортсмена: форма на сайте без базы федерации.

Спортсмен сам пишет данные, виды, PB и SB и прикладывает антидопинговый сертификат (ADeL, I Run Clean, РУСАДА или
национального агентства своей страны). Лицензия БФЛА иностранцу не нужна. Секретарь принимает заявку: спортсмен
заводится участником без карточки (в реестр и поиск не попадает) с регионом-страной, сертификат ложится документом,
виды становятся строками служебной заявки «Иностранные участники». Заявочный результат: SB, если нет — PB."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from django.conf import settings
from django.core.mail import send_mail
from django.db import transaction
from django.utils import timezone

from apps.accounts.models import Organization, Region
from apps.athletes.models import Athlete, AthleteDocument
from apps.competitions.models import Competition, CompetitionEvent

from ..models import Entry, EntryRow, ForeignApplication, ForeignApplicationEvent
from . import checks
from . import validation as v

FOREIGN_ORGANIZATION = "Иностранные участники"
MAX_EVENTS = 5


def form_open(competition: Competition, now=None) -> bool:
    """Форма открыта: организатор включил её и идёт приём заявок."""
    return competition.foreign_entries and competition.published and competition.entries_open(now)


def participation_for(allowed: set[str]) -> str | None:
    """Иностранец не в командном зачёте: лично, а если по возрасту нельзя — вне конкурса."""
    if v.L in allowed:
        return v.L
    if v.VK in allowed:
        return v.VK
    return None


def available_events(competition: Competition, sex: str, birth_date: date | None) -> list[tuple[CompetitionEvent, str | None, str | None]]:
    """Виды по полу (без эстафет): (вид, участие или None если нельзя, пояснение по возрасту)."""
    events = (competition.events.filter(sex=sex).exclude(discipline__group="relay")
              .select_related("discipline", "age_group").order_by("discipline__sort_order", "age_group__category"))
    result = []
    for event in events:
        if birth_date is None:
            result.append((event, v.L, None))
            continue
        allowed, message = v.age_participations(birth_date, checks.age_group_info(event.age_group),
                                                competition.start_date.year, team_scoring=False)
        result.append((event, participation_for(allowed), message))
    return result


@dataclass
class EventChoice:
    event: CompetitionEvent
    pb: str = ""
    sb: str = ""


def _better(a, b, lower: bool) -> bool:
    return a < b if lower else a > b


def check(competition: Competition, *, sex: str, birth_date: date, antidoping_until: date | None,
          choices: list[EventChoice], last_name: str = "", first_name: str = "",
          ) -> tuple[list[str], list[EventChoice]]:
    """Ошибки заявки (по-русски и по-английски) и виды с PB/SB, приведёнными к виду протокола."""
    errors: list[str] = []
    if not choices:
        errors.append("Выберите хотя бы один вид. / Choose at least one event.")
    if len(choices) > MAX_EVENTS:
        errors.append(f"Не больше {MAX_EVENTS} видов. / No more than {MAX_EVENTS} events.")
    if antidoping_until and antidoping_until < competition.start_date:
        errors.append("Антидопинговый сертификат должен действовать на дату старта. "
                      "/ The anti-doping certificate must be valid on the competition date.")
    allowed = {e.pk: (p, msg) for e, p, msg in available_events(competition, sex, birth_date)}
    clean = []
    for choice in choices:
        event = choice.event
        name = event.discipline.name
        part, msg = allowed.get(event.pk, (None, "Вид не для этого пола"))
        if part is None:
            errors.append(f"{name}: {msg or 'не подходит по возрасту'}. / Not allowed for your age or sex.")
            continue
        values = {}
        for key in ("pb", "sb"):
            text = getattr(choice, key).strip()
            if not text:
                values[key] = ("", None)
                continue
            shown, value = checks.normalize_seed(text, event)
            if value is None:
                errors.append(f"{name}: {key.upper()} «{text}» — неверный формат, пример {event.discipline.result_hint}. "
                              f"/ Wrong {key.upper()} format.")
            values[key] = (shown, value)
        pb, sb = values.get("pb", ("", None)), values.get("sb", ("", None))
        if pb[1] is not None and sb[1] is not None and _better(sb[1], pb[1], event.discipline.lower_is_better):
            errors.append(f"{name}: SB не может быть лучше PB. / SB cannot be better than PB.")
        clean.append(EventChoice(event, pb[0], sb[0]))
    if last_name and first_name:
        twin = ForeignApplication.objects.filter(
            competition=competition, last_name__iexact=last_name.strip(), first_name__iexact=first_name.strip(),
            birth_date=birth_date, status__in=[ForeignApplication.Status.PENDING, ForeignApplication.Status.ACCEPTED])
        if twin.exists():
            errors.append("Заявка на этого спортсмена уже подана. / An entry for this athlete has already been submitted.")
    return errors, clean


def foreign_entry(competition: Competition) -> Entry:
    """Служебная заявка соревнования для иностранцев: принята и окончательная, строки в неё добавляет секретарь."""
    org, _ = Organization.objects.get_or_create(name=FOREIGN_ORGANIZATION,
                                                defaults={"kind": Organization.Kind.FOREIGN})
    now = timezone.now()
    entry, _ = Entry.objects.get_or_create(
        competition=competition, organization=org,
        defaults={"status": Entry.Status.ACCEPTED, "submitted_at": now, "final_at": now})
    return entry


def country_region(name: str) -> Region:
    region = Region.objects.filter(name__iexact=name.strip()).first()
    return region or Region.objects.create(name=name.strip()[:100], kind=Region.Kind.COUNTRY, sort_order=500)


@transaction.atomic
def accept(app: ForeignApplication, user=None) -> list[EntryRow]:
    """Принять: участник без карточки, документ, строки заявки. Повторно не принимается."""
    app = ForeignApplication.objects.select_for_update().get(pk=app.pk)
    if app.status == ForeignApplication.Status.ACCEPTED:
        return []
    competition = app.competition
    athlete = Athlete.objects.create(
        last_name=app.last_name, first_name=app.first_name, last_name_lat=app.last_name_lat,
        first_name_lat=app.first_name_lat, sex=app.sex, birth_date=app.birth_date, status=Athlete.Status.GUEST,
        region=country_region(app.country), coaches_text=app.coach[:200])
    doc = AthleteDocument(athlete=athlete, kind=app.antidoping_kind, number=app.antidoping_agency[:50],
                          valid_until=app.antidoping_until)
    doc.file.name = app.antidoping_file.name
    doc.save()
    if app.insurance_file:
        ins = AthleteDocument(athlete=athlete, kind=AthleteDocument.Kind.INSURANCE, number="на соревнование",
                              valid_until=competition.end_date)
        ins.file.name = app.insurance_file.name
        ins.save()
    entry = foreign_entry(competition)
    allowed = {e.pk: p for e, p, _ in available_events(competition, app.sex, app.birth_date)}
    rows = []
    for item in app.events.select_related("event__discipline"):
        seed_text = item.sb or item.pb
        seed, value = checks.normalize_seed(seed_text, item.event) if seed_text else ("", None)
        row = EntryRow.objects.create(
            entry=entry, athlete=athlete, event=item.event, participation=allowed.get(item.event_id) or v.VK,
            seed_result=seed, seed_value=value, seed_from_sb=bool(item.sb), status=EntryRow.Status.ACCEPTED,
            team=app.country[:120])
        item.entry_row = row
        item.save(update_fields=["entry_row"])
        rows.append(row)
    app.status, app.athlete, app.decided_by, app.decided_at = (ForeignApplication.Status.ACCEPTED, athlete, user,
                                                               timezone.now())
    app.reject_reason = ""
    app.save()
    return rows


@transaction.atomic
def reject(app: ForeignApplication, reason: str = "", user=None) -> None:
    """Отклонить. Если заявка уже была принята, её виды снимаются со старта."""
    for item in app.events.exclude(entry_row=None).select_related("entry_row"):
        item.entry_row.status = EntryRow.Status.REMOVED
        item.entry_row.save(update_fields=["status"])
    app.status, app.reject_reason = ForeignApplication.Status.REJECTED, reason.strip()[:255]
    app.decided_by, app.decided_at = user, timezone.now()
    app.save(update_fields=["status", "reject_reason", "decided_by", "decided_at"])


def notify(app: ForeignApplication, link: str = "") -> bool:
    """Письмо спортсмену о решении (по-русски и по-английски). Ошибка почты решение не отменяет."""
    if app.status == ForeignApplication.Status.ACCEPTED:
        subject = f"Заявка принята / Entry accepted: {app.competition.name}"
        body = "Ваша заявка принята. / Your entry has been accepted."
    elif app.status == ForeignApplication.Status.REJECTED:
        subject = f"Заявка отклонена / Entry rejected: {app.competition.name}"
        body = "Ваша заявка отклонена. / Your entry has been rejected."
        if app.reject_reason:
            body += f"\n\n{app.reject_reason}"
    else:
        subject = f"Заявка получена / Entry received: {app.competition.name}"
        body = "Заявка получена и ждёт проверки секретарём. / Your entry has been received and is awaiting review."
    if link:
        body += f"\n\n{link}"
    try:
        return bool(send_mail(subject, body, settings.DEFAULT_FROM_EMAIL, [app.email], fail_silently=False))
    except Exception:  # noqa: BLE001
        return False


def save_application(competition: Competition, data: dict, choices: list[EventChoice]) -> ForeignApplication:
    with transaction.atomic():
        app = ForeignApplication.objects.create(competition=competition, **data)
        ForeignApplicationEvent.objects.bulk_create(
            [ForeignApplicationEvent(application=app, event=c.event, pb=c.pb, sb=c.sb) for c in choices])
    return app
