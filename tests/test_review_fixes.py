"""Разбор внешнего аудита 11.11: посев следующего круга, номера, возраст, замена, поиск, загрузка Excel."""

import io
import zipfile
from datetime import date
from decimal import Decimal as D
from types import SimpleNamespace

import pytest
from django.urls import reverse

from apps.entries.services import entry_excel
from apps.entries.services.validation import K, L, VK, AgeGroupInfo, age_participations
from apps.protocols.services import advance
from apps.protocols.services.seeding import BibPerson, assign_bibs
from tests.test_entries_flow import setup  # noqa: F401


def _row(heat, place, value):
    return {"heat": heat, "place": place, "value": D(value), "status": "", "item": SimpleNamespace(entry_row_id=heat * 10 + place, athlete_id=0)}


def test_heat_winner_seeded_above_fast_time_qualifier():
    rows = [_row(1, 1, "48.50"), _row(1, 2, "48.60"), _row(1, 3, "48.70"),
            _row(2, 1, "47.50"), _row(2, 2, "47.60"), _row(2, 3, "47.70"), _row(2, 4, "47.90")]
    chosen = advance.pick_qualifiers(rows, 2, 1, True)
    order = advance.seeding_order(chosen, True)
    # Сначала победители забегов (по времени), потом вторые места, потом добор по времени
    assert [(r["heat"], r["place"]) for r in order] == [(2, 1), (1, 1), (2, 2), (1, 2), (2, 3)]
    starters, lower = advance._starters(chosen, True, track=True)
    assert lower and [s.seed for s in starters] == [D(1), D(2), D(3), D(4), D(5)]


def test_bibs_stop_at_end_of_range():
    people = [BibPerson(i, 1, "Брестская", f"Ф{i:02}", "И") for i in range(5)]
    assert sorted(assign_bibs(people, start=100, end=104).values()) == [100, 101, 102, 103, 104]
    with pytest.raises(ValueError):
        assign_bibs(people, start=100, end=103)


def test_shifted_birth_years_are_respected():
    shifted = AgeGroupInfo("U20", 2007, 2008)          # для 2027 года по WA U20 это 2008-2009
    assert age_participations(date(2009, 5, 1), shifted, 2027, True)[0] == {L}
    assert age_participations(date(2006, 5, 1), shifted, 2027, True)[0] == {VK}
    assert K in age_participations(date(2008, 5, 1), shifted, 2027, True)[0]


def test_excel_upload_limits():
    big = io.BytesIO()
    with zipfile.ZipFile(big, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("xl/bomb.xml", b"0" * (entry_excel.MAX_UNPACKED_BYTES + 1))
    with pytest.raises(ValueError):
        entry_excel.read_upload(big.getvalue())
    with pytest.raises(ValueError):
        entry_excel.read_upload(b"not a zip")


def test_search_by_full_name(client, setup):
    athlete = setup["athletes"][0]
    client.force_login(setup["rep"])
    client.post(reverse("entries:start", args=[setup["comp"].pk]))
    from apps.entries.models import Entry
    entry = Entry.objects.get(competition=setup["comp"], organization__name__startswith="Брест")
    query = f"{athlete.last_name.lower()} {athlete.first_name[:2]}"
    page = client.get(reverse("entries:athletes", args=[entry.pk]), {"q": query}).content.decode()
    assert athlete.last_name in page


def test_add_row_under_lock_and_replacement_takes_sb(client, admin_client, setup):
    from apps.athletes.models import SeasonBest
    from apps.entries.models import Entry
    client.force_login(setup["rep"])
    client.post(reverse("entries:start", args=[setup["comp"].pk]))
    entry = Entry.objects.get(competition=setup["comp"], organization__name__startswith="Брест")
    a, b = setup["athletes"][:2]
    url = reverse("entries:add_row", args=[entry.pk])
    client.post(url, {"athlete": a.pk, "event": setup["run60"].pk})
    assert entry.active_rows().filter(athlete=a).count() == 1
    row = entry.active_rows().get(athlete=a)
    SeasonBest.objects.create(athlete=b, discipline=setup["run60"].discipline, date=date(setup["comp"].start_date.year, 1, 10),
                              result="6.95", value=D("6.95"))
    admin_client.post(reverse("entries:replace_row", args=[entry.pk, row.pk]), {"athlete": b.pk})
    new = entry.active_rows().get(athlete=b)
    assert new.seed_result == "6.95" and new.seed_from_sb and new.replaces_id == row.pk
