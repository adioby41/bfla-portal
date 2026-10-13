"""Новые спортсмены от представителей: проверка по базе на дубли, форма, файл, решение администратора."""

from datetime import date
from io import BytesIO

from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from openpyxl import Workbook

from apps.accounts.models import Region
from apps.athletes.models import Athlete, NewAthleteRequest
from apps.athletes.services import new_athletes
from tests.test_entries_flow import setup  # noqa: F401


def _form(setup, **extra):
    brest = Region.objects.get(name="Брестская")
    data = {"last_name": "Новиков", "first_name": "Павел", "sex": "M", "birth_date": "2009-04-12", "region": brest.pk}
    data.update(extra)
    return data


def test_matching_rules_exact_similar_new(setup):
    existing = setup["athletes"][0]                     # Бегун0 Иван, 01.03.2010
    exact = new_athletes.find_matches("бегун0", "иван", existing.birth_date)
    assert exact and exact[0].kind == "exact"
    similar_date = new_athletes.find_matches("Бегун0", "Иван", date(2010, 3, 5))
    assert similar_date and similar_date[0].kind == "similar" and "другая дата" in similar_date[0].note
    similar_name = new_athletes.find_matches("Бегунов0", "Иван", existing.birth_date)
    assert not [m for m in similar_name if m.kind == "exact"]
    assert new_athletes.find_matches("Совсем", "Другой", date(1999, 9, 9)) == []
    assert new_athletes.norm("Ёлкин") == new_athletes.norm("елкин")


def test_representative_adds_via_site_exact_duplicate_blocked_new_goes_to_admin(client, setup):
    client.force_login(setup["rep"])
    assert client.get(reverse("athletes:add")).status_code == 200
    client.post(reverse("athletes:add"), _form(setup))
    req = NewAthleteRequest.objects.get()
    assert req.status == "pending" and req.organization.name == "Брестская область" and req.source == "site"
    assert not Athlete.objects.filter(last_name="Новиков").exists()               # в базе до решения нет
    # такого же во второй раз не принимает: заявка уже ждёт
    client.post(reverse("athletes:add"), _form(setup))
    assert NewAthleteRequest.objects.count() == 1
    # спортсмен, который уже в базе, не добавляется
    existing = setup["athletes"][0]
    response = client.post(reverse("athletes:add"), _form(setup, last_name=existing.last_name,
                                                          first_name=existing.first_name,
                                                          birth_date=existing.birth_date.isoformat()), follow=True)
    assert NewAthleteRequest.objects.count() == 1 and "уже в базе" in response.content.decode()


def test_file_upload_validates_rows_and_checks_database(client, setup):
    client.force_login(setup["rep"])
    existing = setup["athletes"][1]

    def book(rows):
        wb = Workbook()
        ws = wb.active
        ws.append(new_athletes.FILE_HEADER)
        for row in rows:
            ws.append(row)
        buf = BytesIO()
        wb.save(buf)
        return SimpleUploadedFile("n.xlsx", buf.getvalue())

    bad = client.post(reverse("athletes:upload"), {"file": book([["", "Иван", "", "", "", "м", "01.01.2009", "", "", ""]])},
                      follow=True)
    assert "Файл не принят" in bad.content.decode() and not NewAthleteRequest.objects.exists()
    rows = [["Соколов", "Артём", "", "Sokolov", "Artem", "м", "03.02.2009", "", "", "Петров П.П."],
            [existing.last_name, existing.first_name, "", "", "", "м", existing.birth_date.strftime("%d.%m.%Y"), "", "", ""]]
    response = client.post(reverse("athletes:upload"), {"file": book(rows)}, follow=True)
    page = response.content.decode()
    assert NewAthleteRequest.objects.count() == 1 and NewAthleteRequest.objects.get().last_name == "Соколов"
    assert "Отправлено администратору: 1 из 2" in page and "уже в базе" in page
    assert client.get(reverse("athletes:add_template")).status_code == 200


def test_admin_decides_create_existing_reject_and_permissions(client, admin_client, setup):
    client.force_login(setup["rep"])
    client.post(reverse("athletes:add"), _form(setup))
    client.post(reverse("athletes:add"), _form(setup, last_name="Бегун0", first_name="Иван", birth_date="2010-03-05"))     # похож на Бегун0
    new, similar = NewAthleteRequest.objects.order_by("id")
    assert similar.possible_duplicate_id == setup["athletes"][0].pk and similar.duplicate_note
    page = admin_client.get(reverse("athletes:review") + "?tab=new").content.decode()
    assert "Новиков" in page and "Похож на спортсмена из базы" in page and "Это он" in page
    assert client.post(reverse("athletes:new_decide", args=[new.pk]), {"action": "create"}).status_code == 403   # не админ
    admin_client.post(reverse("athletes:new_decide", args=[new.pk]), {"action": "create", "comment": "добро"})
    new.refresh_from_db()
    assert new.status == "accepted" and new.created_athlete.last_name == "Новиков" and new.created_athlete.region.name == "Брестская"
    assert Athlete.objects.filter(last_name="Новиков").count() == 1
    admin_client.post(reverse("athletes:new_decide", args=[similar.pk]), {"action": "existing"})
    similar.refresh_from_db()
    assert similar.status == "accepted" and similar.created_athlete_id == setup["athletes"][0].pk
    assert Athlete.objects.filter(last_name="Бегун0").count() == 1                       # новый не создан
    # отклонение и видимость решения представителю
    client.post(reverse("athletes:add"), _form(setup, last_name="Лишний", birth_date="2008-01-01"))
    third = NewAthleteRequest.objects.get(last_name="Лишний")
    admin_client.post(reverse("athletes:new_decide", args=[third.pk]), {"action": "reject", "comment": "не наш"})
    waiting = client.get(reverse("athletes:my") + "?tab=new").content.decode()
    assert "Принята" not in waiting and "Ничего не ждёт ответа" in waiting          # ответ получен: заявки в архиве
    assert "Новые · " not in waiting                                              # число только у неотвеченных
    mine = client.get(reverse("athletes:my") + "?tab=new&show=archive").content.decode()
    assert "Принята" in mine and "Отклонена" in mine and "не наш" in mine
    assert client.get(reverse("athletes:review")).status_code == 403


def test_admin_nav_highlights_review_tab_when_there_are_pending_items(client, admin_client, setup):
    page = admin_client.get(reverse("competitions:home")).content.decode()
    assert "has-pending" not in page and "pending-badge" not in page
    client.force_login(setup["rep"])
    client.post(reverse("athletes:add"), _form(setup))
    page = admin_client.get(reverse("competitions:home")).content.decode()
    assert "has-pending" in page and 'class="pending-badge">1<' in page and "новые спортсмены 1" in page


def test_my_entries_moves_past_competitions_to_archive(client, setup):
    from datetime import timedelta

    from django.utils import timezone

    from apps.competitions.models import Competition
    from apps.entries.models import Entry

    today = timezone.localdate()
    old = Competition.objects.create(name="Прошедший старт", city="Минск", start_date=today - timedelta(days=10),
                                     end_date=today - timedelta(days=9), entries_deadline=timezone.now() - timedelta(days=20))
    Entry.objects.create(competition=old, organization=setup["rep"].profile.organization)
    Entry.objects.create(competition=setup["comp"], organization=setup["rep"].profile.organization)
    client.force_login(setup["rep"])
    current = client.get(reverse("entries:my")).content.decode()
    assert "Тестовый чемпионат" in current and "Прошедший старт" not in current and "Архив · 1" in current
    archive = client.get(reverse("entries:my") + "?tab=archive").content.decode()
    assert "Прошедший старт" in archive and "Тестовый чемпионат" not in archive


def test_my_athletes_tab_counts_only_unanswered(client, setup):
    client.force_login(setup["rep"])
    client.post(reverse("athletes:add"), _form(setup))
    page = client.get(reverse("athletes:my")).content.decode()
    assert "Новые · 1" in page and "Правки ·" not in page and "Документы ·" not in page
    assert "Архив (ответ получен)" not in page                                    # переключатель только внутри вкладок заявок
    inside = client.get(reverse("athletes:my") + "?tab=new").content.decode()
    assert "Ждут ответа" in inside and "Архив (ответ получен)" in inside and "Новиков" in inside
