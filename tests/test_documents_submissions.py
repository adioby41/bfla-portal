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
    client.post(url, {"kind": "license", "file": _pdf("kvitancia.pdf")})
    client.post(url, {"kind": "nada", "file": _pdf("nada.pdf"), "valid_until": "2028-05-01", "number": "N-77"})
    assert DocumentSubmission.objects.count() == 2
    assert not a.documents.exists()  # пока не одобрено, документа у спортсмена нет

    client.force_login(world["fed"])
    page = client.get(reverse("athletes:review_documents")).content.decode()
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
    bad = client.post(url, {"kind": "contract", "file": _pdf("dogovor.pdf")})
    assert bad.status_code == 200 and not DocumentSubmission.objects.exists()
    until = date.today() + timedelta(days=60)
    client.post(url, {"kind": "contract", "file": _pdf("dogovor.pdf"), "region2": brest.pk,
                      "valid_until": until.isoformat()})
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
                           {"kind": "license", "file": SimpleUploadedFile("virus.exe", b"MZ")})
    assert response.status_code == 200 and "PDF или фото" in response.content.decode()
    assert not DocumentSubmission.objects.exists()


def test_representative_cannot_submit_for_foreign_athlete(client, world):
    client.force_login(world["other"])
    assert client.get(reverse("athletes:submit_document", args=[world["athlete"].pk])).status_code == 404
