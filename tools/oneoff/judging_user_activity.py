"""Что в разделе «Судейство» внесли люди через сайт: анкеты, категории, книжки, соревнования, назначения. Только чтение.
DRY = True"""

DRY = True

from django.utils import timezone

from apps.accounts.models import RoleGrant
from apps.judging.models import (Assignment, AssignmentLog, CategoryAward, ChiefReport, CompetitionJudging, Judge,
                                 JudgeNeed, JudgeNote, PastCompetition, Response, Unavailability)

L = timezone.localtime


def who(u):
    return (u.get_full_name() or u.username) if u else "—"


print("== Анкеты судей ==")
for j in Judge.objects.select_related("person", "region", "decided_by").order_by("created_at"):
    aw = list(j.awards.select_related("category"))
    print(f"{L(j.created_at):%d.%m %H:%M} {j.person.full_name} | {j.region} | {j.get_status_display()}"
          f"{' (решил ' + who(j.decided_by) + f' {L(j.decided_at):%d.%m})' if j.decided_at else ''}"
          f" | категория: {', '.join(f'{a.category.short}{' файл' if a.file else ''}{' сверено' if a.verified else ''}' for a in aw) or 'нет'}"
          f" | WARECS: {j.warecs_at or 'нет'}{' +серт.' if j.warecs_file else ''} | спец.: {len(j.specializations)}"
          f" | в реестре: {'да' if j.public else 'нет'}")
print("\n== Книжка: прошлые старты ==")
for p in PastCompetition.objects.select_related("judge__person", "position", "checked_by").order_by("created_at"):
    print(f"{L(p.created_at):%d.%m %H:%M} {p.judge.person.full_name}: {p.name} {p.date_from:%d.%m.%Y} | {p.get_level_display()} | "
          f"{p.position} | {p.get_status_display()}{' (проверил ' + who(p.checked_by) + ')' if p.checked_by else ''}{' | файл' if p.proof else ''}")
print("\n== Занятость ==", Unavailability.objects.count())
for u in Unavailability.objects.select_related("judge__person"):
    print(f"  {u.judge.person.full_name}: {u.date_from:%d.%m}–{u.date_to:%d.%m}")
print("\n== Соревнования с судейством ==")
for cj in CompetitionJudging.objects.select_related("competition", "created_by").order_by("created_at"):
    needs = ", ".join(f"{n.position} {n.count}" for n in JudgeNeed.objects.filter(cj=cj).select_related("position"))
    print(f"{L(cj.created_at):%d.%m %H:%M} {cj.competition.name} ({cj.competition.start_date:%d.%m.%Y}) | {cj.get_level_display()} | "
          f"настроил {who(cj.created_by)} | набор {'открыт' if cj.board_open else 'закрыт'}{' | отменено' if cj.cancelled else ''} | нужны: {needs or '—'}")
    print(f"   отклики: {Response.objects.filter(cj=cj).count()}, назначения: "
          + ", ".join(f"{a.judge.person.full_name} {a.get_status_display()}" for a in Assignment.objects.filter(cj=cj).select_related("judge__person")))
    if ChiefReport.objects.filter(cj=cj).exists():
        print("   есть отчёт главного судьи")
print("\n== Журнал назначений (последние 30) ==")
for g in AssignmentLog.objects.select_related("assignment__judge__person", "assignment__cj__competition", "by").order_by("-at")[:30]:
    print(f"  {L(g.at):%d.%m %H:%M} {g.assignment.judge.person.full_name} → {g.get_status_display()} ({who(g.by)}) {g.assignment.cj.competition.name[:40]}")
print("\n== Пометки в личном деле ==", JudgeNote.objects.count())
print("\n== Роли судейства ==")
for g in RoleGrant.objects.filter(role__in=["judge", "candidate", "chief_judge", "chief_secretary", "reg_chair", "rks_member",
                                            "rks_chair"]).select_related("user").order_by("role"):
    print(f"  {g.role}: {who(g.user)}{' (снята)' if getattr(g, 'revoked_at', None) else ''}")
