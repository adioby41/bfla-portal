"""Письма представителю о решении секретаря по заявке."""

from django.core import mail
from django.urls import reverse

from apps.accounts.models import Profile
from apps.entries.models import Entry
from apps.entries.services import notify
from tests.test_entries_flow import setup  # noqa: F401
from tests.test_rep_resubmit import _submit


def test_status_message_texts():
    subject, body = notify.status_message("returned", "Чемпионат РБ", "Гродненская область", " Нет ЛР у 60 м ", "http://x/1/")
    assert subject == "Заявка возвращена на доработку: Чемпионат РБ"
    assert "Комментарий секретаря: Нет ЛР у 60 м" in body and "http://x/1/" in body
    assert notify.status_message("accepted", "Ч", "К")[0].startswith("Заявка принята")
    assert notify.status_message("rejected", "Ч", "К")[0].startswith("Заявка отклонена")
    assert notify.status_message("submitted", "Ч", "К") is None
    assert notify.status_message("draft", "Ч", "К") is None


def _rep(entry, email):
    profile = Profile.objects.filter(organization=entry.organization, role=Profile.Role.REPRESENTATIVE).first()
    profile.user.email = email
    profile.user.save()
    return profile.user


def test_return_sends_mail_to_representative_once(client, admin_client, setup):
    entry = _submit(client, setup, setup["athletes"][:1])
    _rep(entry, "rep@example.com")
    url = reverse("entries:organizer_entry", args=[entry.pk])
    admin_client.post(url, {"status": "returned", "comment": "Поправьте заявочный"})
    assert len(mail.outbox) == 1
    letter = mail.outbox[0]
    assert letter.to == ["rep@example.com"]            # отправивший и представитель один человек: без повтора
    assert "Поправьте заявочный" in letter.body and f"/entries/{entry.pk}/" in letter.body
    admin_client.post(url, {"status": "returned", "comment": "Поправьте заявочный и ЛР"})
    assert len(mail.outbox) == 1                       # статус не менялся, второе письмо не нужно


def test_no_mail_without_address_and_mail_failure_keeps_status(client, admin_client, setup, monkeypatch):
    entry = _submit(client, setup, setup["athletes"][:1])
    _rep(entry, "")
    url = reverse("entries:organizer_entry", args=[entry.pk])
    admin_client.post(url, {"status": "returned"})
    assert mail.outbox == []
    _rep(entry, "rep@example.com")

    def boom(*args, **kwargs):
        raise OSError("smtp down")

    monkeypatch.setattr(notify, "send_mail", boom)
    Entry.objects.filter(pk=entry.pk).update(status=Entry.Status.SUBMITTED)
    assert admin_client.post(url, {"status": "rejected"}).status_code == 302
    entry.refresh_from_db()
    assert entry.status == Entry.Status.REJECTED
