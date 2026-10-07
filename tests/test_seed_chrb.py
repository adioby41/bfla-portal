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


def test_foreign_team_final_entry_lists_its_athletes(db, admin_client):
    """Россия: в окончательной заявке в списке спортсменов должны быть имена, а не пустые ячейки."""
    from datetime import timedelta

    from django.urls import reverse
    from django.utils import timezone

    from apps.entries.services import final as final_service

    call_command("seed_chrb_2026")
    comp = Competition.objects.get(name__startswith="ТЕСТ. Открытый чемпионат")
    entry = Entry.objects.get(competition=comp, organization__name="Россия")
    assert final_service.pool_ids(entry)
    comp.entries_deadline = timezone.now() - timedelta(hours=1)
    comp.save()
    entry.submitted_at = timezone.now()
    entry.save()
    admin_client.post(reverse("entries:final", args=[entry.pk]), {"action": "open"})
    page = admin_client.get(reverse("entries:final", args=[entry.pk])).content.decode()
    assert "Касторных" in page


def test_second_copy_with_other_name_shares_athletes(db):
    from apps.athletes.models import Athlete

    call_command("seed_chrb_2026")
    athletes = Athlete.objects.count()
    call_command("seed_chrb_2026", name="ТЕСТ-2. Открытый чемпионат РБ в помещении 2026")
    second = Competition.objects.get(name="ТЕСТ-2. Открытый чемпионат РБ в помещении 2026")
    assert Athlete.objects.count() == athletes                      # спортсмены общие, не дублируются
    assert second.events.count() == 30 and EntryRow.objects.filter(entry__competition=second).count() == 454
    assert Competition.objects.filter(name__startswith="ТЕСТ").count() == 2


def test_info_tab_shows_participant_counts(db, client):
    import re

    from django.urls import reverse

    call_command("seed_chrb_2026")
    comp = Competition.objects.get(name__startswith="ТЕСТ. Открытый чемпионат")
    page = client.get(reverse("competitions:detail", args=[comp.pk])).content.decode()
    nums = [int(n) for n in re.findall(r"(?:Всего участников|Мужчин|Женщин): <b>(\d+)</b>", page)]
    assert len(nums) == 3 and nums[0] == nums[1] + nums[2] == 334  # 339 минус 5 только эстафетных


def test_info_teams_sorted_regions_then_minsk_then_foreign(db, client):
    from django.urls import reverse

    call_command("seed_chrb_2026")
    comp = Competition.objects.get(name__startswith="ТЕСТ. Открытый чемпионат")
    page = client.get(reverse("competitions:detail", args=[comp.pk])).content.decode()
    order = ["Брестская область", "Витебская область", "Гомельская область", "Гродненская область", "Минская область",
             "Могилевская область", "г.Минск", "Россия"]
    pos = [page.index(f'<span class="badge">{name} ·') for name in order]
    assert pos == sorted(pos)
