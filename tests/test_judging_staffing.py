"""Этап 2 судейства: набор, отклик, состав, утверждение, ответ судьи, срок ответа, факт работы (ТЗ 5)."""

from datetime import date, timedelta

import pytest
from django.contrib.auth import get_user_model
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import Region
from apps.accounts.services import grants
from apps.competitions.models import Competition
from apps.jobs.models import OutboxEmail
from apps.judging.models import (Assignment, CompetitionJudging, Judge, JudgeNeed, JudgeNote, Level, PastCompetition,
                                 Position)
from apps.judging.services import access, registry, staffing

S = Assignment.Status
TODAY = timezone.localdate()


def region(name="Брестская"):
    return Region.objects.get(name=name)


def user(name):
    return get_user_model().objects.create_user(name, email=f"{name}@example.org", password="x")


def judge(n, reg=None, active=True):
    j = registry.register(email=f"j{n}@example.org", password="Pass-12345", last=f"Судья{n}", first="Иван",
                          middle="", birth=date(1980, 1, n), sex="M", region=reg or region())
    if active:
        registry.confirm(j, None)
    return j


def make_cj(level=Level.REGION, reg=None, start=None, days=1):
    start = start or TODAY + timedelta(days=20)
    c = Competition.objects.create(name="Кубок области", city="Брест", start_date=start,
                                   end_date=start + timedelta(days=days - 1),
                                   entries_deadline=timezone.now() + timedelta(days=5))
    cj = CompetitionJudging.objects.create(competition=c, region=reg or region(), level=level, board_open=True)
    JudgeNeed.objects.create(cj=cj, position=Position.objects.get(name="Главный судья"), count=1)
    return cj


POS = lambda: Position.objects.get(name="Главный судья")  # noqa: E731


def test_who_approves(db):
    brest, gomel = region(), region("Гомельская")
    rks, reg_b = user("rks"), user("regb")
    grants.grant(rks, "rks_chair")
    cj_reg, cj_rep = make_cj(Level.REGION, brest), make_cj(Level.REPUBLIC, brest)
    # регКС в Бресте нет: областные утверждает председатель РКС (решение Димы 06.12.2026)
    assert access.can_approve(rks, cj_reg) and access.can_approve(rks, cj_rep)
    grants.grant(reg_b, "reg_chair", region=brest)
    assert access.can_approve(reg_b, cj_reg) and not access.can_approve(rks, cj_reg)
    assert not access.can_approve(reg_b, cj_rep)
    other = user("rego")
    grants.grant(other, "reg_chair", region=gomel)
    assert not access.can_approve(other, cj_reg) and not access.can_setup(other, cj_reg)
    member = user("member")
    grants.grant(member, "rks_member")
    assert access.can_setup(member, cj_rep) and not access.can_setup(member, cj_reg)
    assert not access.can_approve(member, cj_rep)


def test_board_visibility_and_response(db):
    brest, gomel = region(), region("Гомельская")
    jb, jg = judge(1, brest), judge(2, gomel)
    cj_reg, cj_rep = make_cj(Level.REGION, brest), make_cj(Level.REPUBLIC, brest)
    assert set(staffing.visible_for(jb)) == {cj_reg, cj_rep}
    assert list(staffing.visible_for(jg)) == [cj_rep]
    with pytest.raises(staffing.StaffingError):
        staffing.respond(cj_reg, jg, ["run"], [])
    r = staffing.respond(cj_rep, jg, ["run", "jumps"], ["1999-01-01"])
    assert r.days == [cj_rep.competition.start_date.isoformat()]   # чужие даты отброшены, взяты все дни
    cj_rep.staffed = True
    cj_rep.save()
    assert list(staffing.visible_for(jg)) == []


def test_cycle_approve_reserve_confirm_decline(db):
    j1, j2 = judge(1), judge(2)
    cj = make_cj()
    a1, a2 = staffing.propose(cj, j1, POS()), staffing.propose(cj, j2, POS())
    assert staffing.candidates(cj, cj.needs.first())[0]["taken"]
    staffing.approve(cj, [a1])
    a1.refresh_from_db(), a2.refresh_from_db()
    assert a1.status == S.APPROVED and a1.reply_by == cj.competition.start_date - timedelta(days=5)
    assert a2.status == S.REJECTED and a2.reserve
    assert any(m.to == ["j1@example.org"] for m in OutboxEmail.objects.filter(subject__startswith="Назначение"))
    staffing.reply(a1, True)
    assert a1.status == S.CONFIRMED and staffing.open_places(cj) == 0
    with pytest.raises(staffing.StaffingError):
        staffing.reply(a1, False, "")
    staffing.reply(a1, False, "заболел")
    assert a1.status == S.DECLINED and j1.notes.filter(kind=JudgeNote.Kind.REFUSED).exists()
    assert staffing.open_places(cj) == 1


def test_expire_due(db):
    j1, j2 = judge(1), judge(2)
    cj = make_cj(start=TODAY + timedelta(days=4))
    cj_late = make_cj(start=TODAY + timedelta(days=3))
    a, late = staffing.propose(cj, j1, POS()), staffing.propose(cj_late, j2, POS())
    staffing.approve(cj, [a])
    staffing.approve(cj_late, [late])
    Assignment.objects.filter(pk=a.pk).update(approved_at=timezone.now() - timedelta(days=10),
                                              reply_by=TODAY - timedelta(days=1))
    Assignment.objects.filter(pk=late.pk).update(reply_by=TODAY - timedelta(days=1))   # утверждён поздно
    assert staffing.expire_due(TODAY) == "напоминаний 0, снято 1"
    a.refresh_from_db(), late.refresh_from_db()
    assert a.status == S.NO_REPLY and j1.notes.filter(kind=JudgeNote.Kind.NO_REPLY).exists()
    assert late.status == S.APPROVED   # решение за ГС
    Assignment.objects.filter(pk=late.pk).update(reply_by=TODAY + timedelta(days=1))
    assert staffing.expire_due(TODAY).startswith("напоминаний 1")
    assert staffing.expire_due(TODAY).startswith("напоминаний 0")


def test_mark_worked_goes_to_book(db):
    j1, j2 = judge(1), judge(2)
    cj = make_cj(start=TODAY - timedelta(days=1), days=2)
    a1, a2 = staffing.propose(cj, j1, POS()), staffing.propose(cj, j2, POS())
    Assignment.objects.filter(pk__in=[a1.pk, a2.pk]).update(status=S.CONFIRMED)
    a1.refresh_from_db(), a2.refresh_from_db()
    staffing.mark(a1, True, days=[cj.competition.end_date.isoformat()], review="хорошо")
    staffing.mark(a2, False)
    entry = PastCompetition.objects.get(assignment=a1)
    assert entry.status == PastCompetition.Status.CONFIRMED and entry.date_from == cj.competition.end_date
    assert entry.position.gsk and entry.level == Level.REGION
    assert j1.notes.filter(kind=JudgeNote.Kind.REVIEW, text="хорошо").exists()
    assert j2.notes.filter(kind=JudgeNote.Kind.NO_SHOW).exists()
    staffing.mark(a2, True)   # ГС исправил: пометка снимается
    assert not j2.notes.filter(kind=JudgeNote.Kind.NO_SHOW, removed_at__isnull=True).exists()


def test_chief_can_propose_and_mark_but_not_approve(db):
    cj = make_cj()
    chief = user("chief")
    staffing.set_chief(cj, "chief_judge", chief)
    assert access.can_propose(chief, cj) and access.can_mark(chief, cj) and not access.can_approve(chief, cj)
    rks = user("rks")
    grants.grant(rks, "rks_chair")
    assert not access.can_mark(rks, cj)   # ГС назначен: отмечает он


def test_pages(client, db):
    rks = user("rks")
    grants.grant(rks, "rks_chair")
    j = judge(1)
    cj = make_cj()
    staffing.propose(cj, j, POS())
    client.force_login(rks)
    assert client.get(reverse("judging:competitions")).status_code == 200
    page = client.get(reverse("judging:comp", args=[cj.competition_id]) + f"?pick={cj.needs.first().pk}")
    assert page.status_code == 200 and "Утверждение состава" in page.content.decode()
    r = client.post(reverse("judging:comp", args=[cj.competition_id]),
                    {"action": "approve", "a": [cj.assignments.first().pk]})
    assert r.status_code == 302 and cj.assignments.first().status == S.APPROVED
    client.force_login(j.person.user)
    assert "Подтверждаю" in client.get(reverse("judging:board")).content.decode()
    assert client.get(reverse("judging:comp", args=[cj.competition_id])).status_code == 403
    client.post(reverse("judging:board"), {"action": "accept", "a": cj.assignments.first().pk})
    assert cj.assignments.first().status == S.CONFIRMED


# ───── этап 2б ─────

def test_onsite_replacement(db):
    j1, j2, j3 = judge(1), judge(2), judge(3)
    cj = make_cj(start=TODAY, days=2)
    a1 = staffing.propose(cj, j1, POS())
    Assignment.objects.filter(pk=a1.pk).update(status=S.CONFIRMED)
    a1.refresh_from_db()
    rks = user("rks")
    grants.grant(rks, "rks_chair")
    rks.email = "rks@example.org"
    rks.save()
    rep = staffing.onsite_add(cj, j2, POS(), replaces=a1)
    assert rep.status == S.ONSITE and any("Замена на месте" in m.subject for m in OutboxEmail.objects.all())
    staffing.onsite_decide(rep, True, by=rks)
    assert rep.status == S.WORKED and PastCompetition.objects.filter(assignment=rep).exists()
    late = staffing.onsite_add(cj, j3, POS())
    Assignment.objects.filter(pk=late.pk).update(created_at=timezone.now() - timedelta(days=8))
    assert staffing.onsite_due() == (1, 0)
    Assignment.objects.filter(pk=late.pk).update(created_at=timezone.now() - timedelta(days=15))
    assert staffing.onsite_due() == (0, 1)
    late.refresh_from_db()
    assert late.status == S.WORKED


def test_postpone_and_cancel(db):
    j1, j2 = judge(1), judge(2)
    cj = make_cj(start=TODAY + timedelta(days=30))
    a1, a2 = staffing.propose(cj, j1, POS()), staffing.propose(cj, j2, Position.objects.get(name="Главный секретарь"))
    staffing.approve(cj, [a1, a2])
    staffing.reply(a1, True)
    cj.refresh_from_db()
    c = cj.competition
    c.start_date += timedelta(days=7)
    c.end_date += timedelta(days=7)
    c.save()
    staffing.expire_due()
    a1.refresh_from_db()
    assert a1.status == S.APPROVED and a1.reply_by == c.start_date - timedelta(days=5)
    assert not j1.notes.exists()
    assert any(m.subject.startswith("Перенос") for m in OutboxEmail.objects.all())
    assert staffing.cancel(cj) == 2
    a1.refresh_from_db()
    assert a1.status == S.CANCELLED and not j1.notes.exists() and not PastCompetition.objects.exists()


def test_remove_note_rights(db):
    j1 = judge(1)
    cj = make_cj(start=TODAY - timedelta(days=1))
    a = staffing.propose(cj, j1, POS())
    Assignment.objects.filter(pk=a.pk).update(status=S.CONFIRMED)
    a.refresh_from_db()
    staffing.mark(a, False)
    note = j1.notes.get(kind=JudgeNote.Kind.NO_SHOW)
    chief, stranger = user("chief"), user("stranger")
    staffing.set_chief(cj, "chief_judge", chief)
    assert access.can_remove_note(chief, note) and not access.can_remove_note(stranger, note)
    with pytest.raises(staffing.StaffingError):
        staffing.remove_note(note, chief, "")
    staffing.remove_note(note, chief, "болезнь, справка")
    assert note.removed_at and note.removed_reason == "болезнь, справка"


def test_college_and_reports(client, db):
    j1 = judge(1)
    cj = make_cj()
    a = staffing.propose(cj, j1, POS())
    Assignment.objects.filter(pk=a.pk).update(status=S.CONFIRMED)
    from apps.judging.templatetags.judging_tags import judging_college
    assert judging_college(cj.competition)["rows"] == []
    cj.show_college = True
    cj.save()
    assert [x.pk for x in judging_college(cj.competition)["rows"]] == [a.pk]
    rks = user("rks")
    grants.grant(rks, "rks_chair")
    client.force_login(rks)
    r = client.get(reverse("judging:reports"))
    assert r.status_code == 200 and r["Content-Type"].startswith("application/vnd.openxml")
    client.force_login(j1.person.user)
    assert client.get(reverse("judging:reports")).status_code == 403


def test_started_comp_page_for_chief(client, db):
    j1 = judge(1)
    cj = make_cj(start=TODAY - timedelta(days=1))
    a = staffing.propose(cj, j1, POS())
    Assignment.objects.filter(pk=a.pk).update(status=S.CONFIRMED)
    chief = user("chief")
    staffing.set_chief(cj, "chief_judge", chief)
    client.force_login(chief)
    page = client.get(reverse("judging:comp", args=[cj.competition_id])).content.decode()
    assert "Факт работы" in page and "Замена на месте" in page and "Отчёт главного судьи" in page
    client.post(reverse("judging:comp", args=[cj.competition_id]), {"action": "report", "organization": "свет"})
    assert cj.report.organization == "свет"
    cj.show_college = True
    cj.save()
    assert "Судейская коллегия" in client.get(reverse("competitions:detail", args=[cj.competition_id])).content.decode()
