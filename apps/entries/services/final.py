"""Окончательная заявка: секретарь правит заявку команды перед стартом.

Допустимо только то, что нужно со слов представителя: заменить спортсмена на другого из предварительной
заявки той же команды, поменять участие (к, л, в/к) и вид. Снять спортсмена со старта тоже можно.
Нового спортсмена вне предварительной заявки добавить нельзя."""

from django.utils import timezone

from apps.athletes.models import Athlete
from apps.competitions.models import CompetitionEvent

from ..models import Entry, EntryRow
from . import checks
from . import validation as v


def open_final(entry: Entry) -> None:
    """Запоминает состав предварительной заявки: из него потом выбираются замены."""
    if entry.final_opened_at:
        return
    entry.final_pool = sorted({r.athlete_id for r in entry.rows.exclude(status=EntryRow.Status.DRAFT)})
    entry.final_opened_at = timezone.now()
    entry.save(update_fields=["final_pool", "final_opened_at", "updated_at"])


def actor(user) -> str:
    return user.get_full_name() or user.get_username()


def log(entry: Entry, user, text: str) -> None:
    """Запись в журнал действий: что сделал секретарь."""
    entry.final_log = list(entry.final_log or []) + [
        {"at": timezone.localtime().strftime("%d.%m.%Y %H:%M"), "by": actor(user), "text": text}]
    entry.save(update_fields=["final_log", "updated_at"])


def pool_ids(entry: Entry) -> set[int]:
    """Спортсмены, которые сейчас есть в предварительной заявке команды (в её действующих строках).
    Снятые и замененные из состава уходят; вернуть их или добавить новых может только администратор
    через предварительную заявку."""
    ids = set(entry.active_rows().exclude(status=EntryRow.Status.DRAFT).exclude(event__discipline__group="relay")
              .values_list("athlete_id", flat=True))
    # Только свои спортсмены команды
    return ids & set(checks.organization_athletes(entry.organization).values_list("pk", flat=True))


def pool_athletes(entry: Entry):
    return Athlete.objects.filter(pk__in=pool_ids(entry)).select_related("region", "region2", "school")


def label(row: EntryRow) -> str:
    return f"{row.athlete.full_name}, {row.event.short_label}, {row.get_participation_display()}"


def validate_change(entry: Entry, row: EntryRow | None, athlete: Athlete | None, event: CompetitionEvent | None,
                    participation: str) -> str | None:
    """Текст ошибки или None."""
    if row and athlete is not None and event is not None and             (athlete.pk, event.pk, participation) == (row.athlete_id, row.event_id, row.participation):
        return None  # ничего не меняется (например, правят только заявочный результат)
    if athlete is None or athlete.pk not in pool_ids(entry):
        return "Спортсмен должен быть из предварительной заявки команды"
    if event is None or event.competition_id != entry.competition_id:
        return "Вид не из программы соревнования"
    if event.sex != "X" and athlete.sex != event.sex:
        return "Пол спортсмена не подходит для этого вида"
    allowed, message = v.age_participations(athlete.birth_date, checks.age_group_info(event.age_group),
                                            entry.competition.start_date.year, entry.competition.team_scoring)
    if not allowed:
        return message or "Возраст не подходит для этой группы"
    if participation not in allowed:
        return "Это участие недоступно спортсмену в этом виде"
    others = entry.active_rows().exclude(pk=row.pk) if row else entry.active_rows()
    clash = others.filter(athlete=athlete, event=event).exists()
    if clash:
        return "Этот спортсмен уже заявлен в этом виде"
    if participation == v.K and not event.discipline.is_relay:
        taken = others.filter(event=event, participation=v.K).count()
        if taken >= (event.team_limit or entry.competition.team_limit):
            return "В командном зачёте в этом виде уже полный состав"
    return None


def apply_seed(row: EntryRow, text: str) -> bool:
    """Заявочный результат правит секретарь. True, если изменился."""
    text = text.strip()
    if text == row.seed_result:
        return False
    row.seed_result, row.seed_value = checks.normalize_seed(text, row.event) if text else ("", None)
    row.seed_from_sb = False
    row.save(update_fields=["seed_result", "seed_value", "seed_from_sb"])
    return True


def apply_change(entry: Entry, row: EntryRow, athlete: Athlete, event: CompetitionEvent, participation: str,
                 decline: bool = False) -> bool:
    """Записывает правку, запоминает «Было». True, если что-то изменилось."""
    before = label(row)
    if decline:
        row.status = EntryRow.Status.REMOVED
        row.final_note = f"Снят секретарём. Было: {before}"[:255]
        row.save(update_fields=["status", "final_note"])
        return True
    changed = (athlete.pk, event.pk, participation) != (row.athlete_id, row.event_id, row.participation)
    if not changed:
        return False
    if athlete.pk != row.athlete_id or event.pk != row.event_id:
        sb = checks.season_best(athlete, event)
        row.seed_result, row.seed_value, row.seed_from_sb = (sb.result, sb.value, True) if sb else ("", None, False)
        row.bib = None
    row.athlete, row.event, row.participation = athlete, event, participation
    note = row.final_note.split(" → ")[0] if row.final_note.startswith("Было:") else f"Было: {before}"
    row.final_note = note[:255]
    row.save()
    return True


def add_row(entry: Entry, athlete: Athlete, event: CompetitionEvent, participation: str) -> EntryRow:
    """Спортсмен из предварительной заявки на дополнительный вид."""
    sb = checks.season_best(athlete, event)
    return EntryRow.objects.create(
        entry=entry, athlete=athlete, event=event, participation=participation,
        seed_result=sb.result if sb else "", seed_value=sb.value if sb else None, seed_from_sb=bool(sb),
        status=EntryRow.Status.PENDING, added_after_submit=True,
        final_note=f"Добавлен секретарём: {athlete.full_name}, {event.short_label}"[:255])


def give_bibs(entry: Entry) -> str | None:
    """Нагрудные номера спортсменам заявки из диапазона соревнования, по порядку: следующий свободный после
    уже выданных. Один номер на спортсмена, у кого он уже есть, сохраняется. Ошибка, если номера кончились."""
    competition = entry.competition
    rows = list(entry.active_rows().select_related("athlete"))
    all_rows = EntryRow.objects.filter(entry__competition=competition).exclude(bib__isnull=True)
    taken = {r.athlete_id: r.bib for r in all_rows}
    used = set(taken.values())
    number = competition.bib_from
    new = sorted({r.athlete for r in rows if r.athlete_id not in taken}, key=lambda a: (a.last_name, a.first_name))
    for athlete in new:
        while number in used:
            number += 1
        if number > competition.bib_to:
            return f"Закончились нагрудные номера: диапазон {competition.bib_from}-{competition.bib_to}"
        taken[athlete.pk] = number
        used.add(number)
    for row in rows:
        if row.bib != taken[row.athlete_id]:
            row.bib = taken[row.athlete_id]
            row.save(update_fields=["bib"])
    return None


def finalize(entry: Entry, user) -> str | None:
    """Окончательная заявка сформирована, спортсменам выданы нагрудные номера.
    Возвращает текст ошибки, если остались ошибки проверки или кончились номера."""
    if entry.status in (Entry.Status.WITHDRAWN, Entry.Status.REJECTED):
        return "Заявка отозвана или отклонена командой: сначала верните её в работу"
    issues = checks.entry_issues(entry)
    if checks.has_errors({k: [i for i in val if i.code != "deadline"] for k, val in issues.items()}):
        return "В заявке остались ошибки проверки, исправьте их"
    error = give_bibs(entry)
    if error:
        return error
    entry.final_at = timezone.now()
    entry.final_by = user
    entry.status = Entry.Status.ACCEPTED
    entry.save(update_fields=["final_at", "final_by", "status", "updated_at"])
    entry.rows.filter(status=EntryRow.Status.PENDING).update(status=EntryRow.Status.ACCEPTED)
    return None


def rollback(entry: Entry, user) -> str:
    """Администратор откатывает заявку на шаг назад: сформирована → идёт формирование → принята → на проверке.
    Возвращает название шага, на который вернулись."""
    if entry.final_at:
        reopen(entry)
        step = "Идёт окончательное формирование"
    elif entry.final_opened_at:
        entry.final_opened_at = None
        entry.save(update_fields=["final_opened_at", "updated_at"])
        step = "Принята"
    elif entry.status == Entry.Status.ACCEPTED:
        entry.status = Entry.Status.SUBMITTED
        entry.save(update_fields=["status", "updated_at"])
        entry.rows.filter(status=EntryRow.Status.ACCEPTED).update(status=EntryRow.Status.PENDING)
        step = "Отправлена"
    else:
        return ""
    log(entry, user, f"Откат на шаг назад: {step}")
    return step


def reopen(entry: Entry) -> None:
    entry.final_at = None
    entry.final_by = None
    entry.save(update_fields=["final_at", "final_by", "updated_at"])
