"""Тестовое соревнование ЧРБ 2026 из протоколов: программа, спортсмены, предварительные заявки, повторный запуск."""

from django.core.management import call_command

from apps.competitions.models import Competition
from apps.entries.models import Entry, EntryRow


def test_seed_chrb_2026_creates_program_and_entries_and_is_repeatable(db):
    call_command("seed_chrb_2026")
    comp = Competition.objects.get(name__startswith="ТЕСТ. Открытый чемпионат")
    assert comp.events.count() == 30 and comp.rules_file and comp.schedule_file and comp.image and comp.protocol_logo and comp.partners_image and comp.published
    assert comp.entries_deadline > comp.entries_open_at
    entries = Entry.objects.filter(competition=comp)
    assert entries.count() == 8 and all(e.status == "submitted" for e in entries)
    rows = EntryRow.objects.filter(entry__competition=comp)
    assert rows.count() == 454 and not rows.exclude(status="pending").exists()
    assert not rows.exclude(seed_result="").filter(seed_value__isnull=True).exists()
    call_command("seed_chrb_2026")
    assert EntryRow.objects.filter(entry__competition=comp).count() == 454 and comp.events.count() == 30


def test_seed_pages_open(db, admin_client):
    from django.urls import reverse

    call_command("seed_chrb_2026")
    comp = Competition.objects.get(name__startswith="ТЕСТ. Открытый чемпионат")
    entry = Entry.objects.filter(competition=comp).order_by("-id").first()
    for url in (reverse("competitions:detail", args=[comp.pk]) + "?tab=entered", reverse("entries:organizer", args=[comp.pk]),
                reverse("entries:builder", args=[entry.pk]), reverse("entries:relays", args=[entry.pk])):
        assert admin_client.get(url).status_code == 200, url


def test_photo_report_tile_shows_only_with_link(db, client):
    from django.urls import reverse

    call_command("seed_chrb_2026")
    comp = Competition.objects.get(name__startswith="ТЕСТ. Открытый чемпионат")
    url = reverse("competitions:detail", args=[comp.pk])
    assert "Фотоотчёт" not in client.get(url).content.decode()
    comp.photo_report_url = "https://example.com/album"
    comp.save()
    page = client.get(url).content.decode()
    assert "Фотоотчёт" in page and 'href="https://example.com/album"' in page
