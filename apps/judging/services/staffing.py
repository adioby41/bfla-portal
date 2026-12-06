"""Соревнования и назначения судей (ТЗ 5): набор, отклик, состав, утверждение, ответ судьи, факт работы."""

from datetime import date, timedelta

from django.db import transaction
from django.db.models import Max, Q
from django.utils import timezone

from apps.accounts.services import grants

from ..models import (Assignment, AssignmentLog, CompetitionJudging, Judge, JudgeNote, Level, PastCompetition,
                      Settlement)
from . import notify

S = Assignment.Status
REPLY_DAYS = 5  # срок ответа не позже чем за 5 суток до начала (ТЗ 5.3)


class StaffingError(ValueError):
    pass


def guess_place(city: str):
    """Регион по населённому пункту из справочника СОАТО: (пункт, регион) или (None, None)."""
    name = (city or "").strip()
    for prefix in ("г.", "г ", "аг.", "гп ", "д."):
        if name.lower().startswith(prefix):
            name = name[len(prefix):].strip()
    if not name:
        return None, None
    found = list(Settlement.objects.filter(name__iexact=name).select_related("region")[:5])
    if not found:
        return None, None
    best = next((s for s in found if s.kind in ("г.", "г")), found[0])
    return best, best.region


def default_reply_by(competition) -> date:
    return competition.start_date - timedelta(days=REPLY_DAYS)


def _log(a: Assignment, by=None, note=""):
    AssignmentLog.objects.create(assignment=a, status=a.status, by=by, note=note[:255])


def _set(a: Assignment, status, by=None, note="", **fields):
    a.status = status
    for k, v in fields.items():
        setattr(a, k, v)
    a.save()
    _log(a, by, note)


def comp_days(competition) -> list[date]:
    d, out = competition.start_date, []
    while d <= competition.end_date:
        out.append(d)
        d += timedelta(days=1)
    return out


# ───── отклик ─────

def respond(cj: CompetitionJudging, judge: Judge, groups, days, comment=""):
    from ..models import Response
    if judge.status != Judge.Status.ACTIVE:
        raise StaffingError("Откликаться могут действующие судьи.")
    if not cj.on_board:
        raise StaffingError("Набор на это соревнование закрыт.")
    if cj.regional and judge.region_id != cj.region_id:
        raise StaffingError("На областные и районные старты другого региона откликнуться нельзя.")
    if not groups:
        raise StaffingError("Выберите хотя бы одну группу должностей.")
    valid = {d.isoformat() for d in comp_days(cj.competition)}
    days = [d for d in days if d in valid] or sorted(valid)
    r, _ = Response.objects.update_or_create(cj=cj, judge=judge, defaults={
        "groups": list(groups), "days": days, "comment": comment[:255]})
    return r


def withdraw(cj, judge):
    cj.responses.filter(judge=judge).delete()


# ───── подбор ─────

def overlaps(judge: Judge, cj: CompetitionJudging):
    """Другие действующие назначения судьи в те же или соседние даты (ТЗ 5.3: предупреждение, не запрет)."""
    c = cj.competition
    return (Assignment.objects.filter(judge=judge, status__in=Assignment.LIVE)
            .exclude(cj=cj)
            .filter(cj__competition__start_date__lte=c.end_date + timedelta(days=1),
                    cj__competition__end_date__gte=c.start_date - timedelta(days=1))
            .select_related("cj__competition"))


def busy(judge: Judge, cj: CompetitionJudging):
    c = cj.competition
    return judge.busy.filter(date_from__lte=c.end_date, date_to__gte=c.start_date)


def last_judged(judge: Judge):
    return judge.history.filter(status=PastCompetition.Status.CONFIRMED).aggregate(d=Max("date_to"))["d"]


def candidates(cj: CompetitionJudging, need=None) -> list[dict]:
    """Судьи для подбора: отклики и подходящие действующие судьи с признаками (ТЗ 5.4).
    Сортировка: откликнулись, без пересечений и занятости, без пометок, давно не судили."""
    qs = Judge.objects.filter(status=Judge.Status.ACTIVE).select_related("person", "region")
    if cj.regional:
        qs = qs.filter(region=cj.region)
    responses = {r.judge_id: r for r in cj.responses.all()}
    taken = set(cj.assignments.filter(status__in=Assignment.LIVE).values_list("judge_id", flat=True))
    today = timezone.localdate()
    rows = []
    for j in qs:
        award = j.current_award()
        if need and need.min_category and (not award or award.category.order < need.min_category.order):
            continue
        last = last_judged(j)
        notes = list(j.notes.filter(removed_at__isnull=True, kind__in=(JudgeNote.Kind.NO_SHOW, JudgeNote.Kind.REFUSED,
                                                                         JudgeNote.Kind.NO_REPLY)))
        row = {"judge": j, "award": award, "response": responses.get(j.pk), "taken": j.pk in taken,
               "overlaps": list(overlaps(j, cj)), "busy": list(busy(j, cj)), "last": last,
               "stale": last is None or (today - last).days > 365, "notes": notes}
        rows.append(row)
    rows.sort(key=lambda r: (r["response"] is None, bool(r["overlaps"] or r["busy"]), len(r["notes"]),
                             r["last"] or date.min, r["judge"].person.last_name))
    return rows


@transaction.atomic
def propose(cj: CompetitionJudging, judge: Judge, position, by=None, days=None) -> Assignment:
    if judge.status != Judge.Status.ACTIVE:
        raise StaffingError(f"{judge}: не действующий судья.")
    if cj.assignments.filter(judge=judge, position=position, status__in=Assignment.LIVE).exists():
        raise StaffingError(f"{judge} уже в составе на эту должность.")
    r = cj.responses.filter(judge=judge).first()
    a = Assignment.objects.create(cj=cj, judge=judge, position=position, proposed_by=by,
                                  days=days or (r.days if r else [d.isoformat() for d in comp_days(cj.competition)]))
    _log(a, by, "предложен в состав")
    return a


@transaction.atomic
def remove_proposal(a: Assignment, by=None):
    if a.status != S.PROPOSED:
        raise StaffingError("Убрать можно только предложенного, но ещё не утверждённого судью.")
    a.delete()


# ───── утверждение и ответ судьи ─────

@transaction.atomic
def approve(cj: CompetitionJudging, chosen: list[Assignment], by=None, link="") -> int:
    """Утвердить выбранных. Остальные предложенные на те же должности уходят в резерв (ТЗ 5.3)."""
    reply_by = cj.reply_by or default_reply_by(cj.competition)
    n = 0
    for a in chosen:
        if a.status != S.PROPOSED:
            continue
        _set(a, S.APPROVED, by, "состав утверждён", approved_by=by, approved_at=timezone.now(), reply_by=reply_by,
             reminded=False)
        notify.assigned(a, link)
        n += 1
    positions = {a.position_id for a in chosen}
    chosen_ids = {a.pk for a in chosen}
    for a in cj.assignments.filter(status=S.PROPOSED, position_id__in=positions).exclude(pk__in=chosen_ids):
        _set(a, S.REJECTED, by, "резерв", reserve=True, reason="резерв")
    return n


@transaction.atomic
def reject(a: Assignment, by=None, comment=""):
    if a.status not in (S.PROPOSED, S.APPROVED):
        raise StaffingError("Отклонить можно предложенного или ещё не ответившего судью.")
    _set(a, S.REJECTED, by, comment or "отклонён", reason=comment[:255])


@transaction.atomic
def reply(a: Assignment, accept: bool, reason="", by=None, link=""):
    """Ответ судьи на назначение. Отказ после подтверждения пишется в личное дело (ТЗ 5.3)."""
    if a.status not in (S.APPROVED, S.CONFIRMED):
        raise StaffingError("На это назначение уже нельзя ответить.")
    if accept:
        if a.status == S.APPROVED:
            _set(a, S.CONFIRMED, by, "подтвердил", was_confirmed=True)
        return
    if not reason.strip():
        raise StaffingError("Напишите причину отказа.")
    after = a.status == S.CONFIRMED
    _set(a, S.DECLINED, by, reason, reason=reason[:255])
    if after:
        JudgeNote.objects.create(judge=a.judge, kind=JudgeNote.Kind.REFUSED, text=reason,
                                 competition=a.cj.competition, author=by)
    notify.declined(a, link)


def expire_due(today=None) -> str:
    """Задача планировщика: напоминание за сутки до срока и снятие не ответивших (ТЗ 5.3).
    Если состав утвердили меньше чем за 5 суток до старта, назначения сами не снимаются: решение за ГС."""
    today = today or timezone.localdate()
    reminded = expired = 0
    for a in Assignment.objects.filter(status=S.APPROVED, reminded=False, reply_by=today + timedelta(days=1)) \
            .select_related("cj__competition", "judge__person"):
        notify.reminder(a)
        a.reminded = True
        a.save(update_fields=["reminded"])
        reminded += 1
    for a in Assignment.objects.filter(status=S.APPROVED, reply_by__lt=today).select_related("cj__competition",
                                                                                              "judge__person"):
        start = a.cj.competition.start_date
        if a.approved_at and timezone.localtime(a.approved_at).date() > start - timedelta(days=REPLY_DAYS):
            continue
        with transaction.atomic():
            _set(a, S.NO_REPLY, None, "срок ответа прошёл")
            JudgeNote.objects.create(judge=a.judge, kind=JudgeNote.Kind.NO_REPLY, competition=a.cj.competition,
                                     text=f"не ответил до {a.reply_by:%d.%m.%Y}")
            notify.no_reply(a)
        expired += 1
    return f"напоминаний {reminded}, снято {expired}"


# ───── после соревнования ─────

@transaction.atomic
def mark(a: Assignment, worked: bool, days=None, review="", by=None):
    """Факт работы (ТЗ 5.3): отработано идёт в книжку и прогресс, неявка в личное дело."""
    if a.status not in (S.CONFIRMED, S.APPROVED, S.WORKED, S.NO_SHOW):
        raise StaffingError(f"{a.judge}: отметить можно только назначенного судью.")
    c = a.cj.competition
    if days is not None:
        a.days = days
    a.review = review.strip()
    if worked:
        _set(a, S.WORKED, by, "отработал")
        entry_days = sorted(a.days) or [c.start_date.isoformat()]
        PastCompetition.objects.update_or_create(assignment=a, defaults=dict(
            judge=a.judge, competition=c, name=c.name, date_from=date.fromisoformat(entry_days[0]),
            date_to=date.fromisoformat(entry_days[-1]), place=c.city, level=a.cj.level, kind=a.cj.kind,
            official=a.cj.official, position=a.position, status=PastCompetition.Status.CONFIRMED,
            comment="назначение на портале", checked_by=by, checked_at=timezone.now()))
        a.judge.notes.filter(kind=JudgeNote.Kind.NO_SHOW, competition=c, removed_at__isnull=True).update(
            removed_at=timezone.now(), removed_by=by, removed_reason="исправлено: отработал")
    else:
        _set(a, S.NO_SHOW, by, "не явился")
        PastCompetition.objects.filter(assignment=a).delete()
        if not a.judge.notes.filter(kind=JudgeNote.Kind.NO_SHOW, competition=c, removed_at__isnull=True).exists():
            JudgeNote.objects.create(judge=a.judge, kind=JudgeNote.Kind.NO_SHOW, competition=c, author=by)
    note = a.judge.notes.filter(kind=JudgeNote.Kind.REVIEW, competition=c).first()
    if a.review:
        if note:
            note.text = a.review
            note.save(update_fields=["text"])
        else:
            JudgeNote.objects.create(judge=a.judge, kind=JudgeNote.Kind.REVIEW, competition=c, text=a.review,
                                     author=by)
    elif note:
        note.delete()


# ───── роли соревнования ─────

def set_chief(cj: CompetitionJudging, role: str, user, by=None):
    """Главный судья или главный секретарь соревнования (роль с охватом «соревнование»)."""
    if user is None:
        for g in grants.active().filter(role=role, competition_id=cj.competition_id):
            grants.revoke(g, by=by, note="снят в карточке соревнования")
        return None
    return grants.grant(user, role, competition=cj.competition, note=f"{cj.competition}")


def chiefs(cj: CompetitionJudging) -> dict:
    out = {}
    for g in grants.active().filter(role__in=("chief_judge", "chief_secretary"),
                                    competition_id=cj.competition_id).select_related("user__person"):
        out[g.role] = g.user
    return out


def visible_for(judge: Judge, today=None):
    """Доска набора судьи."""
    today = today or timezone.localdate()
    qs = (CompetitionJudging.objects.filter(board_open=True, staffed=False, competition__end_date__gte=today)
          .select_related("competition", "region").prefetch_related("needs__position")
          .order_by("competition__start_date"))
    return qs.filter(Q(level__in=[Level.INTERNATIONAL, Level.REPUBLIC, Level.REPUBLIC_YOUTH]) | Q(region=judge.region))


def open_places(cj: CompetitionJudging) -> int:
    need = sum(n.count for n in cj.needs.all())
    taken = cj.assignments.filter(status__in=(S.APPROVED, S.CONFIRMED, S.WORKED), reserve=False).count()
    return max(need - taken, 0)
