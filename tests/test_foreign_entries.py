"""Заявка иностранного спортсмена: форма на сайте, проверка, приём секретарём."""

from datetime import date, timedelta

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from django.utils import timezone

from apps.athletes.models import Athlete
from apps.competitions.models import AgeGroup, Competition, CompetitionEvent, Discipline
from apps.entries.models import EntryRow, ForeignApplication
from apps.entries.services import checks, foreign

PDF = b"%PDF-1.4\n%test\n"


@pytest.fixture
def comp(db, settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path
    comp = Competition.objects.create(
        name="Международный турнир", city="Минск", start_date=date(2027, 1, 14), end_date=date(2027, 1, 16),
        entries_deadline=timezone.now() + timedelta(days=10), foreign_entries=True)
    sen = AgeGroup.objects.create(competition=comp, category="SEN")
    comp.run60 = CompetitionEvent.objects.create(competition=comp, discipline=Discipline.objects.get(code="run-60"),
                                                 age_group=sen, sex="M")
    comp.lj = CompetitionEvent.objects.create(competition=comp, discipline=Discipline.objects.get(code="long-jump"),
                                              age_group=sen, sex="M")
    comp.lj_w = CompetitionEvent.objects.create(competition=comp, discipline=Discipline.objects.get(code="long-jump"),
                                                age_group=sen, sex="F")
    return comp


def form_data(comp, **kw):
    data = {"last_name": "Smith", "first_name": "John", "sex": "M", "birth_date": "1998-05-04", "country": "Латвия",
            "email": "john@example.com",
            "wa_url": "https://worldathletics.org/athletes/latvia/john-smith-14123456", "antidoping_kind": "adel", "antidoping_until": "2027-12-31",
            "antidoping_file": SimpleUploadedFile("adel.pdf", PDF, content_type="application/pdf"),
            f"ev_{comp.run60.pk}": "1", f"pb_{comp.run60.pk}": "6.81", f"sb_{comp.run60.pk}": "6,9",
            f"ev_{comp.lj.pk}": "1", f"pb_{comp.lj.pk}": "7.45"}
    data.update(kw)
    return data


def test_check_formats_pb_sb_and_rejects_bad_ones(comp):
    errors, clean = foreign.check(comp, sex="M", birth_date=date(1998, 5, 4), antidoping_until=date(2027, 12, 31),
                                  choices=[foreign.EventChoice(comp.run60, "6.81", "6,9")])
    assert errors == [] and clean[0].sb == "6.90"
    errors, _ = foreign.check(comp, sex="M", birth_date=date(1998, 5, 4), antidoping_until=date(2027, 12, 31),
                              choices=[foreign.EventChoice(comp.run60, "6.95", "6.80")])
    assert any("SB не может быть лучше PB" in e for e in errors)
    errors, _ = foreign.check(comp, sex="M", birth_date=date(1998, 5, 4), antidoping_until=date(2027, 1, 1),
                              choices=[foreign.EventChoice(comp.lj_w)])
    assert any("сертификат" in e for e in errors) and any("пола" in e for e in errors)


def test_public_form_submit_accept_and_start(client, admin_client, comp):
    page = client.get(reverse("entries:foreign_apply", args=[comp.pk]))
    assert page.status_code == 200 and "Foreign athlete entry" in page.content.decode()
    response = client.post(reverse("entries:foreign_apply", args=[comp.pk]), form_data(comp))
    app = ForeignApplication.objects.get()
    assert response.url == reverse("entries:foreign_status", args=[app.token])
    assert {(i.event_id, i.pb, i.sb) for i in app.events.all()} == {(comp.run60.pk, "6.81", "6.90"),
                                                                    (comp.lj.pk, "7.45", "")}
    assert "На проверке" in client.get(response.url).content.decode()
    # Секретарь видит заявку и принимает её
    assert "Smith John" in admin_client.get(reverse("entries:foreign_list", args=[comp.pk])).content.decode()
    admin_client.post(reverse("entries:foreign_decide", args=[app.pk]), {"action": "accept"})
    app.refresh_from_db()
    athlete = app.athlete
    assert app.status == "accepted" and athlete.is_guest and athlete.region.name == "Латвия"
    rows = {r.event_id: r for r in EntryRow.entered(comp).filter(athlete=athlete)}
    assert rows[comp.run60.pk].seed_result == "6.90" and rows[comp.run60.pk].participation == "l"
    assert rows[comp.lj.pk].seed_result == "7.45" and rows[comp.run60.pk].affiliation(comp) == "Латвия"
    # Лицензия БФЛА не нужна, сертификат ADeL засчитан: ошибок проверки нет
    issues = checks.entry_issues(rows[comp.run60.pk].entry)
    assert not checks.has_errors(issues)
    assert not Athlete.objects.exclude(status=Athlete.Status.GUEST).exists()     # в базу федерации не попал
    page = admin_client.get(reverse("entries:organizer", args=[comp.pk])).content.decode()
    assert "Иностранные участники" in page and "Иностранные спортсмены" in page
    assert "Foreign athletes" in client.get(reverse("competitions:detail", args=[comp.pk])).content.decode()
    # Снять со старта
    admin_client.post(reverse("entries:foreign_decide", args=[app.pk]), {"action": "reject", "reason": "Нет визы"})
    assert not EntryRow.entered(comp).filter(athlete=athlete).exists()


def test_form_errors_keep_input_and_block_duplicates(client, comp):
    bad = client.post(reverse("entries:foreign_apply", args=[comp.pk]), form_data(comp, **{f"sb_{comp.run60.pk}": "abc"}))
    assert bad.status_code == 200 and "неверный формат" in bad.content.decode()
    assert not ForeignApplication.objects.exists()
    client.post(reverse("entries:foreign_apply", args=[comp.pk]), form_data(comp))
    again = client.post(reverse("entries:foreign_apply", args=[comp.pk]), form_data(comp))
    assert "уже подана" in again.content.decode() and ForeignApplication.objects.count() == 1


def test_fake_pdf_and_belarus_rejected(client, comp):
    fake = SimpleUploadedFile("adel.pdf", b"<html>", content_type="application/pdf")
    response = client.post(reverse("entries:foreign_apply", args=[comp.pk]),
                           form_data(comp, antidoping_file=fake, country="Беларусь"))
    text = response.content.decode()
    assert "не PDF" in text and "заявляет их команда" in text and not ForeignApplication.objects.exists()


def test_wa_profile_link_required(client, comp):
    for url in ("", "https://example.com/athletes/latvia/x-1", "https://worldathletics.org/"):
        response = client.post(reverse("entries:foreign_apply", args=[comp.pk]), form_data(comp, wa_url=url))
        assert response.status_code == 200
    assert not ForeignApplication.objects.exists()


def test_form_off_or_closed(client, comp):
    comp.foreign_entries = False
    comp.save()
    assert client.get(reverse("entries:foreign_apply", args=[comp.pk])).status_code == 404
    comp.foreign_entries, comp.entries_deadline = True, timezone.now() - timedelta(days=1)
    comp.save()
    response = client.post(reverse("entries:foreign_apply", args=[comp.pk]), form_data(comp))
    assert "закрыт" in response.content.decode() and not ForeignApplication.objects.exists()


def test_organizer_pages_need_organizer(client, comp):
    assert client.get(reverse("entries:foreign_list", args=[comp.pk])).status_code == 302
