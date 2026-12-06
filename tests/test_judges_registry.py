"""Реестр судей: регистрация, связь с карточкой человека, подтверждение регКС, права, история."""

from datetime import date

import pytest
from django.contrib.auth import get_user_model

from apps.accounts.models import Region
from apps.accounts.services import grants
from apps.athletes.models import Athlete
from apps.judging.models import Judge, JudgeCategory, Level, Kind, PastCompetition, Position
from apps.judging.services import access, registry

D = date(1980, 2, 3)


def regions():
    return Region.objects.get(name="Брестская"), Region.objects.get(name="Гомельская")


def reg(**kw):
    brest, _ = regions()
    data = dict(email="ivanov@example.org", password="Pass-12345", last="Иванов", first="Пётр", middle="Сергеевич",
                birth=D, sex="M", region=brest)
    data.update(kw)
    return registry.register(**data)


def user(name):
    return get_user_model().objects.create_user(name, password="x")


def test_register_links_to_athlete_card(db):
    brest, _ = regions()
    a = Athlete.objects.create(last_name="Иванов", first_name="Пётр", middle_name="Сергеевич", sex="M",
                               birth_date=D, region=brest)
    j = reg(category=JudgeCategory.objects.get(code="first"), category_date=date(2019, 4, 2), document="123")
    a.refresh_from_db()
    assert j.person_id == a.person_id and j.person.user.username == "ivanov@example.org"
    assert j.status == Judge.Status.CANDIDATE and j.current_award() is None   # категория ещё не сверена
    assert grants.active_roles(j.person.user) == {"candidate"}


def test_register_twice_or_taken_email(db):
    reg()
    with pytest.raises(registry.RegistrationError):
        reg(last="Петров")


def test_card_with_other_account_is_not_hijacked(db):
    brest, _ = regions()
    first = reg()
    u = user("other")
    j = registry.register(user=u, email="o@example.org", last="Иванов", first="Пётр", middle="Сергеевич", birth=D,
                          sex="M", region=brest)
    assert j.person_id != first.person_id


def test_confirm_and_reject_by_region_chair(db):
    brest, gomel = regions()
    j = reg(category=JudgeCategory.objects.get(code="sport"), category_date=date(2024, 1, 10))
    chair_b, chair_g, rks = user("cb"), user("cg"), user("rks")
    grants.grant(chair_b, "reg_chair", region=brest)
    grants.grant(chair_g, "reg_chair", region=gomel)
    grants.grant(rks, "rks_chair")
    assert access.can_review(chair_b, j) and not access.can_review(chair_g, j) and access.can_review(rks, j)
    assert access.can_see_private(j.person.user, j) and not access.can_see_private(chair_g, j)
    assert list(access.reviewable(chair_g, Judge.objects.all())) == []
    registry.confirm(j, chair_b)
    j.refresh_from_db()
    assert j.status == Judge.Status.ACTIVE and j.current_award().category.code == "sport"
    assert grants.active_roles(j.person.user) == {"judge"}
    registry.reject(j, chair_b, "не судил")
    assert grants.active_roles(j.person.user) == set()


def test_check_past_fixes_level(db):
    j = reg()
    item = PastCompetition.objects.create(judge=j, name="Чемпионат области", date_from=date(2024, 5, 1),
                                          date_to=date(2024, 5, 2), place="Брест", level=Level.REGION,
                                          kind=Kind.CHAMPIONSHIP, position=Position.objects.get(name="Главный судья"))
    registry.check_past(item, user("cb"), ok=True, level=Level.REPUBLIC, official=False)
    item.refresh_from_db()
    assert item.status == "confirmed" and item.level == "republic" and not item.official


def test_become_page_flow(db, client):
    from django.urls import reverse
    brest, _ = regions()
    assert client.get(reverse("judging:become")).status_code == 200
    r = client.post(reverse("judging:become"), {
        "last": "Сидорова", "first": "Анна", "middle": "", "birth": "1990-05-06", "sex": "F", "region": brest.pk,
        "email": "anna@example.org", "phone": "+375291112233", "password": "Pass-12345",
        "specializations": ["run", "jumps"], "category": JudgeCategory.objects.get(code="first").pk,
        "category_date": "2022-03-01", "document": "77", "public": "on", "consent": "on"})
    assert r.status_code == 302 and r.url == reverse("judging:me")
    page = client.get(reverse("judging:me")).content.decode()
    assert "Анкета у председателя коллегии" in page and "ждёт сверки" in page
    # прошлый старт из кабинета
    pos = Position.objects.get(name="Главный секретарь")
    client.post(reverse("judging:me"), {"action": "past", "past-name": "Кубок области", "past-date_from": "2024-06-01",
                                        "past-date_to": "2024-06-02", "past-place": "Брест", "past-level": "region",
                                        "past-kind": "cup", "past-official": "on", "past-position": pos.pk})
    item = PastCompetition.objects.get()
    assert item.status == "pending" and item.judge.person.last_name == "Сидорова"
    # не в реестре, пока кандидат
    assert reverse("judging:card", args=[item.judge.pk]) not in client.get(reverse("judging:registry")).content.decode()

    chair = user("chair")
    grants.grant(chair, "reg_chair", region=brest)
    stranger = user("x")
    client.force_login(stranger)
    assert client.get(reverse("judging:review")).status_code == 403
    assert client.get(reverse("judging:card", args=[item.judge.pk])).status_code == 403
    client.force_login(chair)
    page = client.get(reverse("judging:review")).content.decode()
    assert "Сидорова Анна" in page and "Кубок области" in page
    client.post(reverse("judging:check", args=[item.pk]), {f"p{item.pk}-level": "republic", f"p{item.pk}-kind": "cup",
                                                         f"p{item.pk}-official": "on", "action": "confirm"})
    client.post(reverse("judging:decide", args=[item.judge.pk]), {"action": "confirm"})
    item.refresh_from_db()
    assert item.status == "confirmed" and item.level == "republic" and item.judge.status == "active"
    client.logout()
    page = client.get(reverse("judging:registry")).content.decode()
    assert "Сидорова Анна" in page and "1К" in page and "anna@example.org" not in page
    card = client.get(reverse("judging:card", args=[item.judge.pk])).content.decode()
    assert "anna@example.org" not in card and "Кубок области" not in card


def test_reject_needs_reason(db, client):
    from django.urls import reverse
    brest, _ = regions()
    j = reg()
    chair = user("chair")
    grants.grant(chair, "reg_chair", region=brest)
    client.force_login(chair)
    client.post(reverse("judging:decide", args=[j.pk]), {"action": "reject"})
    j.refresh_from_db()
    assert j.status == "candidate"
    client.post(reverse("judging:decide", args=[j.pk]), {"action": "reject", "reason": "Не из лёгкой атлетики"})
    j.refresh_from_db()
    assert j.status == "rejected"


def test_notifications_and_invite(db, client):
    from django.core import mail
    from django.urls import reverse
    brest, _ = regions()
    chair = user("chair")
    chair.email = "chair@example.org"
    chair.save()
    grants.grant(chair, "reg_chair", region=brest)
    client.post(reverse("judging:become"), {
        "last": "Сидорова", "first": "Анна", "birth": "1990-05-06", "sex": "F", "region": brest.pk,
        "email": "anna@example.org", "phone": "1", "password": "Pass-12345", "consent": "on"})
    assert [m.to for m in mail.outbox] == [["chair@example.org"]]
    client.force_login(chair)
    j = Judge.objects.get()
    client.post(reverse("judging:decide", args=[j.pk]), {"action": "confirm"})
    assert mail.outbox[-1].to == ["anna@example.org"] and "подтверждены" in mail.outbox[-1].subject
    client.post(reverse("judging:invite"), {"email": "New@Example.org"})
    m = mail.outbox[-1]
    assert m.to == ["new@example.org"] and "/password/reset/" in m.body
    link = m.body.split("http://testserver")[1].split()[0]
    client.logout()
    r = client.get(link, follow=True)
    r = client.post(r.redirect_chain[-1][0], {"new_password1": "Strong-Pass-1", "new_password2": "Strong-Pass-1"})
    assert r.status_code == 302
    assert client.login(username="new@example.org", password="Strong-Pass-1")


@pytest.mark.django_db
def test_judging_home(client):
    from django.urls import reverse
    page = client.get(reverse("judging:home")).content.decode()
    assert reverse("judging:registry") in page and reverse("judging:become") in page
    assert "Коллегию" not in page


def test_category_file_and_warecs(db, client, settings, tmp_path):
    """Подтверждение категории и сертификат WARECS: загрузка и кто видит файл."""
    from django.core.files.uploadedfile import SimpleUploadedFile
    from django.urls import reverse
    settings.MEDIA_ROOT = tmp_path
    brest, _ = regions()
    pdf = SimpleUploadedFile("cat.pdf", b"%PDF-1.4 test", content_type="application/pdf")
    r = client.post(reverse("judging:become"), {
        "last": "Сидорова", "first": "Анна", "middle": "", "birth": "1990-05-06", "sex": "F", "region": brest.pk,
        "email": "anna@example.org", "phone": "+375291112233", "password": "Pass-12345",
        "category": JudgeCategory.objects.get(code="first").pk, "category_date": "2022-03-01", "document": "77",
        "category_file": pdf, "warecs_at": "2025-01-10", "public": "on", "consent": "on"})
    assert r.status_code == 302
    j = Judge.objects.get()
    award = j.awards.get()
    assert award.file.name.startswith("judging/awards/") and j.warecs_at == date(2025, 1, 10)
    # не тот формат
    bad = SimpleUploadedFile("x.exe", b"MZ", content_type="application/octet-stream")
    client.post(reverse("judging:me"), {"action": "award_file", "award": award.pk, "file": bad})
    award.refresh_from_db()
    assert award.file.name.endswith(".pdf")
    # сертификат WARECS из кабинета
    img = SimpleUploadedFile("w.png", b"\x89PNG\r\n", content_type="image/png")
    client.post(reverse("judging:me"), {"action": "warecs", "w-warecs_at": "2025-02-01", "w-warecs_file": img})
    j.refresh_from_db()
    assert j.warecs_at == date(2025, 2, 1) and j.warecs_file.name.startswith("judging/warecs/")
    page = client.get(reverse("judging:me")).content.decode()
    assert "пройден 01.02.2025" in page and award.file.url in page
    # файл видит сам судья и председатель, чужой нет
    assert client.get(award.file.url).status_code == 200
    client.force_login(user("x"))
    assert client.get(award.file.url).status_code == 403
    assert client.get(j.warecs_file.url).status_code == 403
    chair = user("chair")
    grants.grant(chair, "reg_chair", region=brest)
    client.force_login(chair)
    assert client.get(j.warecs_file.url).status_code == 200
    assert award.file.url in client.get(reverse("judging:review")).content.decode()


def test_levels_and_kinds():
    assert [c for c, _ in Level.choices] == ["international", "republic", "region", "minsk"]
    labels = dict(Kind.choices).values()
    for k in ("Универсиада", "Турнир", "Спартакиада", "ОДМ"):
        assert k in labels
