"""Протоколы: имя документа, номер и версия, логотип и партнёры, итоговый и технический бланки."""

from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse

from apps.protocols.models import HeatEntry, ProtocolIssue
from apps.protocols.services import documents
from tests.test_start_lists import comp  # noqa: F401  (общая фикстура соревнования)

PNG = (b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x06\x00\x00\x00\x1f\x15\xc4\x89"
       b"\x00\x00\x00\rIDATx\x9cc\xf8\xff\xff?\x00\x05\xfe\x02\xfe\xa7\x9a\xa0\xa0\x00\x00\x00\x00IEND\xaeB`\x82")


def _page(response) -> str:
    """Страница для печати, если нет WeasyPrint; иначе PDF без текста для проверки."""
    return response.content.decode() if response["Content-Type"] != "application/pdf" else ""


def test_document_names(admin_client, comp):
    admin_client.post(reverse("protocols:build", args=[comp.pk]))
    run60 = comp.events.get(discipline__code="run-60")
    lj = comp.events.get(discipline__code="long-jump")
    user = None
    assert documents.issue(run60, "SL", user)["name"] == "AT-60-M-h----.SL1..v1"
    assert documents.issue(lj, "SL", user)["name"] == "AT-LJ-M-f----.SL1..v1"
    assert documents.issue(lj, "RS", user)["name"].startswith("AT-LJ-M-f----.RS1")
    assert documents.issue(lj, "TP", user)["name"].startswith("AT-LJ-M-f----.TP1")


def test_number_and_version_change_only_on_changes(admin_client, comp):
    admin_client.post(reverse("protocols:build", args=[comp.pk]))
    lj = comp.events.get(discipline__code="long-jump")
    first = documents.issue(lj, "SL", None)
    again = documents.issue(lj, "SL", None)
    assert first == again and ProtocolIssue.objects.filter(event=lj, kind="SL").count() == 1

    comp.name = "Новое название"
    comp.save()
    lj = comp.events.get(discipline__code="long-jump")
    assert documents.issue(lj, "SL", None)["name"].endswith("SL1..v2")  # поменялась шапка: версия

    item = HeatEntry.objects.filter(heat__event=lj).first()
    item.position = 99
    item.save()
    lj = comp.events.get(discipline__code="long-jump")
    assert documents.issue(lj, "SL", None)["name"].endswith("SL2..v1")  # поменялся состав: номер


def test_pdf_pages_with_logo_partners_and_issuer(admin_client, comp):
    admin_client.post(reverse("protocols:build", args=[comp.pk]))
    comp.protocol_logo = SimpleUploadedFile("logo.png", PNG, content_type="image/png")
    comp.partners_image = SimpleUploadedFile("partners.png", PNG, content_type="image/png")
    comp.save()
    lj = comp.events.get(discipline__code="long-jump")
    run60 = comp.events.get(discipline__code="run-60")
    for name, event, text in [
        ("protocols:event_pdf", lj, "Стартовый протокол"),
        ("protocols:event_results_pdf", run60, "ИТОГОВЫЙ ПРОТОКОЛ"),
        ("protocols:event_tech_pdf", lj, "ТЕХНИЧЕСКИЙ ПРОТОКОЛ"),
        ("protocols:event_tech_pdf", run60, "Рефери по бегам"),
    ]:
        response = admin_client.get(reverse(name, args=[event.pk]))
        assert response.status_code == 200
        if response["Content-Type"] == "application/pdf":
            assert response.content[:4] == b"%PDF"
            assert ".pdf" in response["Content-Disposition"] and "AT-" in response["Content-Disposition"]
        else:
            page = _page(response)
            assert text in page
            if name != "protocols:event_tech_pdf":                     # у технического протокола нет подвала и логотипов
                assert "Сформирован" in page and "AT-" in page
                assert "partners" in page and "logo" in page
    for name in ("protocols:competition_results_pdf", "protocols:competition_tech_pdf"):
        assert admin_client.get(reverse(name, args=[comp.pk])).status_code == 200


def test_new_documents_closed_for_representative(client, comp):
    from django.contrib.auth import get_user_model

    from apps.accounts.models import Organization, Profile

    user = get_user_model().objects.create_user("rep", password="x-test-123")
    Profile.objects.create(user=user, organization=Organization.objects.get(name="Брестская область"))
    client.force_login(user)
    run60 = comp.events.get(discipline__code="run-60")
    assert client.get(reverse("protocols:event_results_pdf", args=[run60.pk])).status_code == 403
    assert client.get(reverse("protocols:event_tech_pdf", args=[run60.pk])).status_code == 403
