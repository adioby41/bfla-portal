"""Окончательная заявка: секретарь правит заявку команды перед стартом.

Допустимо только то, что нужно со слов представителя: заменить спортсмена на другого из предварительной
заявки той же команды, поменять участие (к, л, в/к) и вид. Снять спортсмена со старта тоже можно.
Нового спортсмена вне предварительной заявки добавить нельзя."""

import re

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
    """Спортсмены предварительной заявки: состав на момент открытия плюс тех, кого администратор добавил
    или заменил в предварительной заявке позже. Добавленные секретарём в окончательной в состав не входят."""
    later = (entry.rows.exclude(status=EntryRow.Status.DRAFT).exclude(final_note__startswith="Добавлен секретарём")
             .values_list("athlete_id", flat=True))
    ids = set(entry.final_pool) | set(later)
    # Только свои спортсмены команды: чужих в окончательную заявку добавить нельзя
    return ids & set(checks.organization_athletes(entry.organization).values_list("pk", flat=True))


def remember(entry: Entry, athlete_ids) -> None:
    """Спортсмен предварительной заявки остаётся в составе навсегда, даже если его заменили или сняли."""
    missing = set(athlete_ids) - set(entry.final_pool)
    if missing:
        entry.final_pool = sorted(set(entry.final_pool) | missing)
        entry.save(update_fields=["final_pool", "updated_at"])


def sync_pool(entry: Entry) -> None:
    """Состав дополняется всеми, кто сейчас в строках предварительной заявки, и теми, кого журнал называет
    замененными или снятыми (так возвращаются те, кто пропал до этой правки)."""
    ids = set(pool_ids(entry))
    names = set()
    for item in entry.final_log or []:
        names.update(re.findall(r"(?:Было|Снят|Добавлен): ([^,.]+?)(?:,|\.| →)", item.get("text", "")))
    if names:
        for athlete in checks.organization_athletes(entry.organization):
            if athlete.full_name in names:
                ids.add(athlete.pk)
    remember(entry, ids)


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
    if athlete.sex != event.sex:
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
    if not row.final_note.startswith("Добавлен секретарём"):
        remember(entry, [row.athlete_id])  # заменённый или снятый спортсмен остаётся в составе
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


def finalize(entry: Entry, user) -> str | None:
    """Окончательная заявка сформирована. Возвращает текст ошибки, если в заявке остались ошибки проверки."""
    issues = checks.entry_issues(entry)
    if checks.has_errors({k: [i for i in val if i.code != "deadline"] for k, val in issues.items()}):
        return "В заявке остались ошибки проверки, исправьте их"
    entry.final_at = timezone.now()
    entry.final_by = user
    entry.status = Entry.Status.ACCEPTED
    entry.save(update_fields=["final_at", "final_by", "status", "updated_at"])
    entry.rows.filter(status=EntryRow.Status.PENDING).update(status=EntryRow.Status.ACCEPTED)
    return None


def reopen(entry: Entry) -> None:
    entry.final_at = None
    entry.final_by = None
    entry.save(update_fields=["final_at", "final_by", "updated_at"])
