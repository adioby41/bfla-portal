"""Справка о спортсменах для LIMIT Арены: athletes.zip с PB/SB по видам."""

import csv
import io
import zipfile
from datetime import date

from django.urls import reverse

from apps.athletes.models import PersonalBest, SeasonBest
from apps.entries.models import EntryRow
from apps.lynx.services.arena import arena_rows
from apps.protocols.services.start_lists import build_start
from tests.test_start_lists import comp  # noqa: F401


def test_rows_have_bib_event_number_and_bests_of_that_discipline(comp):
    build_start(comp, seed=1)
    row = EntryRow.objects.filter(entry__competition=comp, event__discipline__code="long-jump").select_related(
        "athlete", "event").first()
    a = row.athlete
    run60 = comp.events.get(discipline__code="run-60")
    PersonalBest.objects.create(athlete=a, discipline=row.event.discipline, result="7.85", date=date(2025, 7, 1))
    SeasonBest.objects.create(athlete=a, discipline=row.event.discipline, result="7.60", date=date(2027, 1, 5),
                              wind=3)
    PersonalBest.objects.create(athlete=a, discipline=run60.discipline, result="6.70", date=date(2025, 2, 1))
    SeasonBest.objects.create(athlete=a, discipline=run60.discipline, result="6.75", date=date(2026, 2, 1))  # прошлый сезон
    rows = [r for r in arena_rows(comp) if r["номер"] == row.bib]
    by_event = {r["вид"]: r for r in rows}
    lj = by_event[row.event.lynx_number]
    assert (lj["фамилия"], lj["PB"], lj["SB"]) == (a.last_name, "7.85", "7.60*")
    run = by_event[run60.lynx_number]
    assert (run["PB"], run["SB"]) == ("6.70", "")
    assert lj["команда"]


def test_zip_download_for_organizer(comp, admin_client, client):
    build_start(comp, seed=1)
    url = reverse("protocols:arena_zip", args=[comp.pk])
    assert client.get(url).status_code in (302, 403)
    response = admin_client.get(url)
    assert response.status_code == 200
    z = zipfile.ZipFile(io.BytesIO(response.content))
    text = z.read("athletes.csv").decode("utf-8-sig")
    rows = list(csv.reader(io.StringIO(text), delimiter=";"))
    assert rows[0] == ["номер", "фамилия", "имя", "вид", "PB", "SB", "команда", "фото"]
    assert len(rows) == 1 + 16        # 11 на 60 м и 5 в длину, черновик не идёт


def test_records_for_events(comp):
    from apps.athletes.models import NationalRecord
    from apps.lynx.services.arena import arena_records
    lj = comp.events.get(discipline__code="long-jump")
    NationalRecord.objects.create(category="RB", sex="M", source_name="Прыжок в длину", discipline=lj.discipline,
                                  result="8.38", athletes="Корнелюк С.")
    NationalRecord.objects.create(category="RB", sex="M", source_name="Прыжок в длину (ш/т)", discipline=lj.discipline,
                                  short_track=True, result="8.21", athletes="Шулепов")
    rows = {r["вид"]: r for r in arena_records(comp)}
    lj.refresh_from_db()
    assert rows[lj.lynx_number]["рекорд"] == "8.21"          # манеж — шорт-трек
    assert rows[lj.lynx_number]["подпись"] == "Рекорд РБ"
