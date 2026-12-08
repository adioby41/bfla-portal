"""Документы от команд: членский, НАДА, договор о второй области со сроком; закрытые файлы."""

from datetime import date, timedelta

import pytest
from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse

from apps.accounts.models import Organization, Profile, Region
from apps.athletes.models import Athlete, AthleteDocument, DocumentSubmission
from apps.entries.services.checks import organization_athletes


@pytest.fixture
def world(db, settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path
    User = get_user_model()
    grodno_org = Organization.objects.get(name="Гродненская область")
    brest_org = Organization.objects.get(name="Брестская область")
    rep = User.objects.create_user("grodno", password="x-test-123")
    Profile.objects.create(user=rep, organization=grodno_org)
    other = User.objects.create_user("brest", password="x-test-123")
    Profile.objects.create(user=other, organization=brest_org)
    fed = User.objects.create_user("fed", password="x-test-123")
    Profile.objects.create(user=fed, role=Profile.Role.ADMIN)
    athlete = Athlete.objects.create(last_name="Иванов", first_name="Пётр", sex="M", birth_date=date(2005, 3, 1),
                                     region=Region.objects.get(name="Гродненская"))
    return {"rep": rep, "other": other, "fed": fed, "athlete": athlete, "brest": Region.objects.get(name="Брестская")}


def _pdf(name="doc.pdf"):
    return SimpleUploadedFile(name, b"%PDF-1.4 test", content_type="application/pdf")


def test_license_and_nada_submission_accepted_with_date(client, world):
    a = world["athlete"]
    client.force_login(world["rep"])
    url = reverse("athletes:submit_document", args=[a.pk])
    assert client.get(url).status_code == 200
    # членский и НАДА одной отправкой
    client.post(url, {"license_file": _pdf("kvitancia.pdf"), "nada_file": _pdf("nada.pdf"),
                      "nada_valid_until": "2028-05-01", "nada_number": "N-77"})
    assert DocumentSubmission.objects.count() == 2
    assert not a.documents.exists()  # пока не одобрено, документа у спортсмена нет

    client.force_login(world["fed"])
    page = client.get(reverse("athletes:review"), {"tab": "documents"}).content.decode()
    assert "Иванов Пётр" in page and "Оплата членского" in page and "Сертификат" in page
    lic, nada = DocumentSubmission.objects.order_by("id")
    client.post(reverse("athletes:review_document_decide", args=[lic.pk]),
                {"action": "accept", "valid_until": "2027-12-31"})
    client.post(reverse("athletes:review_document_decide", args=[nada.pk]), {"action": "reject", "comment": "нечитаемо"})
    assert a.valid_document("license", date(2027, 6, 1))
    assert not a.valid_document("license", date(2028, 1, 2))
    assert not a.documents.filter(kind="nada").exists()
    nada.refresh_from_db()
    assert (nada.status, nada.review_comment) == ("rejected", "нечитаемо")


def test_accept_requires_future_date(client, world):
    item = DocumentSubmission.objects.create(athlete=world["athlete"], kind="license", file="private/x.pdf")
    client.force_login(world["fed"])
    client.post(reverse("athletes:review_document_decide", args=[item.pk]),
                {"action": "accept", "valid_until": "2020-01-01"})
    item.refresh_from_db()
    assert item.status == "pending"


def test_contract_enables_second_region_until_expiry(client, world):
    a, brest = world["athlete"], world["brest"]
    client.force_login(world["rep"])
    url = reverse("athletes:submit_document", args=[a.pk])
    # договор без срока и без области не принимается формой
    bad = client.post(url, {"contract_file": _pdf("dogovor.pdf")})
    assert bad.status_code == 200 and not DocumentSubmission.objects.exists()
    until = date.today() + timedelta(days=60)
    client.post(url, {"contract_file": _pdf("dogovor.pdf"), "contract_region2": brest.pk,
                      "contract_valid_until": until.isoformat()})
    item = DocumentSubmission.objects.get()
    a.refresh_from_db()
    assert a.affiliation == "Гродненская"  # до одобрения только первая область

    client.force_login(world["fed"])
    client.post(reverse("athletes:review_document_decide", args=[item.pk]),
                {"action": "accept", "valid_until": until.isoformat()})
    a.refresh_from_db()
    assert a.affiliation == "Гродненская-Брестская" and a.region2_until == until
    assert a in organization_athletes(Organization.objects.get(name="Брестская область"))
    assert a.documents.filter(kind="contract", valid_until=until).exists()

    # после окончания договора только первая область, и Брестская его уже не заявляет
    after = until + timedelta(days=1)
    assert a.affiliation_for("region", after) == "Гродненская"
    a.region2_until = date.today() - timedelta(days=1)
    a.save()
    assert a.affiliation == "Гродненская"
    assert a not in organization_athletes(Organization.objects.get(name="Брестская область"))
    assert a in organization_athletes(Organization.objects.get(name="Гродненская область"))


def test_private_files_need_permission_but_public_folders_do_not(client, world, settings):
    item = DocumentSubmission.objects.create(athlete=world["athlete"], organization=world["rep"].profile.organization,
                                             kind="nada", file=_pdf("secret.pdf"))
    url = "/media/" + item.file.name
    assert client.get(url).status_code == 403  # аноним
    client.force_login(world["other"])
    assert client.get(url).status_code == 403  # чужая организация
    client.force_login(world["rep"])
    assert client.get(url).status_code == 200  # приславшая организация
    client.force_login(world["fed"])
    assert client.get(url).status_code == 200
    assert client.get("/media/../config/settings.py").status_code in (403, 404)

    public = settings.MEDIA_ROOT / "competitions" / "images"
    public.mkdir(parents=True)
    (public / "cover.png").write_bytes(b"png")
    client.logout()
    assert client.get("/media/competitions/images/cover.png").status_code == 200


def test_wrong_file_type_rejected(client, world):
    client.force_login(world["rep"])
    response = client.post(reverse("athletes:submit_document", args=[world["athlete"].pk]),
                           {"license_file": SimpleUploadedFile("virus.exe", b"MZ")})
    assert response.status_code == 200 and "PDF или фото" in response.content.decode()
    assert not DocumentSubmission.objects.exists()


def test_representative_cannot_submit_for_foreign_athlete(client, world):
    client.force_login(world["other"])
    assert client.get(reverse("athletes:submit_document", args=[world["athlete"].pk])).status_code == 404


def test_all_three_documents_at_once_and_contract_fields_hidden_until_file(client, world):
    client.force_login(world["rep"])
    url = reverse("athletes:submit_document", args=[world["athlete"].pk])
    page = client.get(url).content.decode()
    assert 'id="contract-details"' in page and "hidden" in page.split('id="contract-details"')[1][:200]
    until = (date.today() + timedelta(days=90)).isoformat()
    client.post(url, {"license_file": _pdf("a.pdf"), "nada_file": _pdf("b.pdf"), "contract_file": _pdf("c.pdf"),
                      "contract_region2": world["brest"].pk, "contract_valid_until": until})
    assert sorted(DocumentSubmission.objects.values_list("kind", flat=True)) == ["contract", "license", "nada"]
    empty = client.post(url, {"comment": "без файлов"})
    assert "хотя бы один документ" in empty.content.decode()


def test_my_athletes_three_tabs(client, world):
    from apps.athletes.models import AthleteChangeRequest

    a = world["athlete"]
    DocumentSubmission.objects.create(athlete=a, organization=world["rep"].profile.organization, kind="license",
                                      file="private/x.pdf")
    AthleteChangeRequest.objects.create(athlete=a, organization=world["rep"].profile.organization, changes={
        "last_name": {"label": "фамилия", "old": "Иванов", "new": "Иванофф", "value": "Иванофф"}})
    client.force_login(world["rep"])
    url = reverse("athletes:my")
    page = client.get(url).content.decode()
    assert "Иванов Пётр" in page and "лицензия БФЛА)" not in page and "Иванофф" not in page
    assert "Правки · 1" in page and "Документы · 1" in page and "Спортсмены · 1" in page
    page = client.get(url, {"tab": "changes"}).content.decode()
    assert "Иванофф" in page and "Иванов Пётр</a>" not in page
    page = client.get(url, {"tab": "documents"}).content.decode()
    assert "лицензия БФЛА)" in page and "Иванофф" not in page
    response = client.post(reverse("athletes:submit_document", args=[a.pk]), {"license_file": _pdf("z.pdf")})
    assert response.url.endswith("?tab=documents")


def test_organizer_sees_only_foreign_files_of_own_competition(client, world):
    """Секретарь не видит документы и договоры команд; файлы иностранцев только своего соревнования."""
    from django.utils import timezone

    from apps.competitions.models import Competition
    from apps.entries.models import ForeignApplication

    User = get_user_model()
    sec1 = User.objects.create_user("sec1", password="x-test-123")
    Profile.objects.create(user=sec1, role=Profile.Role.ORGANIZER)
    sec2 = User.objects.create_user("sec2", password="x-test-123")
    Profile.objects.create(user=sec2, role=Profile.Role.ORGANIZER)
    comp = Competition.objects.create(name="Турнир", city="Минск", start_date=date(2027, 1, 14),
                                      end_date=date(2027, 1, 14), entries_deadline=timezone.now())
    comp.secretaries.add(sec1)
    app = ForeignApplication.objects.create(
        competition=comp, last_name="Smith", first_name="John", sex="M", birth_date=date(1998, 5, 4),
        country="Латвия", email="j@example.com", wa_url="https://worldathletics.org/x", antidoping_kind="adel",
        antidoping_until=date(2027, 12, 31), antidoping_file=_pdf("adel.pdf"), insurance_file=_pdf("ins.pdf"))
    submission = DocumentSubmission.objects.create(athlete=world["athlete"], kind="nada", file=_pdf("nada.pdf"),
                                                   organization=world["rep"].profile.organization)
    doc = AthleteDocument.objects.create(athlete=world["athlete"], kind="nada", file=_pdf("cert.pdf"),
                                         valid_until=date(2027, 12, 31))

    foreign_urls = ["/media/" + app.antidoping_file.name, "/media/" + app.insurance_file.name]
    team_urls = ["/media/" + submission.file.name, "/media/" + doc.file.name]
    client.force_login(sec1)
    assert [client.get(u).status_code for u in foreign_urls] == [200, 200]
    assert [client.get(u).status_code for u in team_urls] == [403, 403]
    client.force_login(sec2)                                 # секретарь другого соревнования
    assert [client.get(u).status_code for u in foreign_urls + team_urls] == [403] * 4
    client.force_login(world["fed"])
    assert [client.get(u).status_code for u in foreign_urls + team_urls] == [200] * 4
