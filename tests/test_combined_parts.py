"""Многоборье по видам: очки WA по видам, сумма и место после каждого вида, ввод, Lynx, протокол."""

from datetime import date, datetime, timedelta
from decimal import Decimal as D

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import Organization, Region
from apps.athletes.models import Athlete
from apps.competitions.models import AgeGroup, Competition, CompetitionEvent, Discipline
from apps.entries.models import Entry, EntryRow
from apps.protocols.models import CombinedPart, HeatEntry
from apps.protocols.services import combined_parts as cp
from apps.protocols.services.start_lists import build_start
from apps.scoring.services import combined as tables


def test_program_parsing_and_defaults():
    assert tables.parse_program("100, длина, Ядро, высота, 400, 110 м с/б, ДИСК, шест, копьё, 1500") == \
        tables.PROGRAMS["DEC_M"]
    with pytest.raises(ValueError):
        tables.parse_program("100, бадминтон")
    assert tables.default_program("combined-5", "F", True) == ["60H", "HJ", "SP", "LJ", "800"]
    assert tables.default_program("combined-5", "M", True) == ["60H", "LJ", "SP", "HJ", "1000"]
    assert tables.default_program("combined-7-sh", "M") == tables.PROGRAMS["HEP_M_INDOOR"]
    assert tables.default_program("combined-8", "M")[3] == "400"
    assert tables.default_program("combined-4", "M") == []


def test_standings_running_totals_and_shared_places():
    s = tables.standings({"a": [900, 800, None], "b": [850, 850, 700], "c": [None, None, None]}, 3)
    assert s["a"].totals == [900, 1700, None] and s["b"].totals == [850, 1700, 2400]
    assert s["a"].places == [1, 1, None] and s["b"].places == [2, 1, 1]       # равная сумма делит место
    assert s["c"].places == [None, None, None]


@pytest.fixture
def pent(db):
    tz = timezone.get_current_timezone()
    comp = Competition.objects.create(name="Зимний", city="Гомель", season="indoor", start_date=date(2027, 1, 20),
                                      end_date=date(2027, 1, 21), entries_deadline=timezone.now() + timedelta(days=1))
    sen = AgeGroup.objects.create(competition=comp, category="SEN", birth_year_to=2007)
    event = CompetitionEvent.objects.create(competition=comp, discipline=Discipline.objects.get(code="combined-5"),
                                            age_group=sen, sex="F", start_at=datetime(2027, 1, 20, 10, 0, tzinfo=tz))
    org = Organization.objects.get(name="Брестская область")
    entry = Entry.objects.create(competition=comp, organization=org, status=Entry.Status.SUBMITTED)
    region = Region.objects.get(name="Брестская")
    for i, name in enumerate(["Альфа", "Бета", "Гамма"]):
        athlete = Athlete.objects.create(last_name=name, first_name="Анна", sex="F", birth_date=date(2002, 3, 1 + i),
                                         region=region)
        EntryRow.objects.create(status="pending", entry=entry, athlete=athlete, event=event)
    build_start(comp, seed=1)
    return event


def _items(event):
    return {i.athlete.last_name: i for i in HeatEntry.objects.filter(heat__event=event).select_related("athlete")}


def test_parts_give_points_totals_and_places(pent):
    assert cp.program(pent) == ["60H", "HJ", "SP", "LJ", "800"]
    items = _items(pent)
    a, b, g = items["Альфа"].pk, items["Бета"].pk, items["Гамма"].pk
    cp.save_part(pent, 1, {a: {"result_value": D("8.40")}, b: {"result_value": D("8.215")},
                           g: {"result_value": D("8.90")}})
    cp.save_part(pent, 2, {a: {"result_value": D("1.84")}, b: {"result_value": D("1.66")},
                           g: {"status": "DNS"}})
    parts = {(p.heat_entry_id, p.index): p for p in CombinedPart.objects.all()}
    assert parts[(b, 1)].result == "8.22"                          # время вверх до сотых
    assert parts[(a, 1)].points == tables.points("F", "60H", 8.40)
    assert parts[(b, 1)].points == tables.points("F", "60H", 8.22)
    assert parts[(b, 1)].place == 1 and parts[(a, 1)].place == 2 and parts[(b, 1)].part_place == 1
    assert parts[(a, 2)].total == parts[(a, 1)].points + tables.points("F", "HJ", 1.84)
    assert parts[(a, 2)].place == 1
    assert parts[(g, 2)].points is None and parts[(g, 2)].result == "DNS"
    items = _items(pent)
    assert items["Альфа"].place == 1 and items["Альфа"].result == str(parts[(a, 2)].total)
    assert items["Гамма"].status == "DNF" and items["Гамма"].place is None   # снялась после 1-го вида
    # пустой ввод убирает вид
    cp.save_part(pent, 2, {g: {"status": "", "result_value": None}})
    assert not CombinedPart.objects.filter(heat_entry_id=g, index=2).exists()
    assert _items(pent)["Гамма"].status == ""


def test_secretary_page_saves_part(pent, admin_client):
    items = _items(pent)
    url = reverse("protocols:combined", args=[pent.pk])
    assert admin_client.get(url).status_code == 200
    data = {f"r-{i.pk}": v for i, v in zip(items.values(), ["8.45", "DNF", "8,70"])}
    response = admin_client.post(url + "?part=1", {"part": 1, **data, "next": "1"})
    assert response.status_code == 302 and response["Location"].endswith("?part=2")
    assert CombinedPart.objects.filter(index=1).count() == 3
    assert CombinedPart.objects.get(heat_entry=items["Бета"]).points == 0
    page = admin_client.get(url).content.decode()
    assert "Ход многоборья" in page
    # программа и номер Lynx
    admin_client.post(url, {"action": "settings", "program": "60H, HJ, SP, LJ, 800", "lynx_from": "9401"})
    pent.refresh_from_db()
    assert pent.combined_lynx_from == 9401


def test_lif_for_combined_part(pent):
    from apps.lynx.services.lif_apply import apply_lif

    pent.combined_lynx_from = 9411
    pent.save()
    items = list(HeatEntry.objects.filter(heat__event=pent).select_related("entry_row", "athlete"))
    assert cp.locate(pent.competition, 9415) == (pent, 5) and cp.locate(pent.competition, 9416) is None
    lines = ["9415,1,1,800m Pentathlon,,,,,,800,10:00:00"]
    for n, i in enumerate(items, 1):
        lines.append(f"{n},{i.entry_row.bib},{n},{i.athlete.last_name},Анна,Br,2:1{n}.123,,,,,,F")
    report = apply_lif(pent.competition, "9415-1-01.lif", "\n".join(lines).encode("utf-8"))
    assert report.applied == 3, report.errors
    part = CombinedPart.objects.get(heat_entry=items[0], index=5)
    assert part.code == "800" and part.result == "2:11.13" and part.source == "lif"
    assert part.points == tables.points("F", "800", "2:11.13")


def test_results_pdf_has_block_per_athlete(pent, admin_client):
    items = _items(pent)
    for n, code_values in enumerate([("8.40", "8.50", "8.60"), ("1.80", "1.75", "1.70")], 1):
        cp.save_part(pent, n, {i.pk: {"result_value": D(v)} for i, v in zip(items.values(), code_values)})
    from apps.protocols import views

    block = views._event_block(pent)
    block["heats"] = list(block["heats"])
    views._prepare_results(block)
    views._results_sections(block, None)
    table = block["sections"][0]["table"]
    assert table.kind == "combined" and [c.head for c in table.cols][4:9] == ["60 с/б", "Высота", "Ядро", "Длина", "800"]
    assert sum(table.widths()) + table.filler <= 190.01
    assert [s["title"] for s in block["sections"][1:]] == ["1. 60 м с/б", "2. Высота"]
    response = admin_client.get(reverse("protocols:event_results_pdf", args=[pent.pk]))
    from io import BytesIO

    from pypdf import PdfReader

    text = "".join(p.extract_text() for p in PdfReader(BytesIO(response.content)).pages).lower()
    assert "очки" in text and "сумма" in text and "высота" in text



def test_online_sum_updates_after_live_attempt(pent, client):
    from apps.lynx.models import LiveAttempt

    comp = pent.competition
    comp.published = True
    comp.save()
    pent.combined_lynx_from = 9401
    pent.save()
    items = _items(pent)
    cp.save_part(pent, 1, {i.pk: {"result_value": D(v)} for i, v in zip(items.values(), ("8.60", "8.70", "8.30"))})
    alpha = items["Альфа"]
    # 2-й вид (высота) идёт: Альфа взяла 1.80 — сумма сразу растёт, хотя секретарь ещё не принял
    LiveAttempt.objects.create(competition=comp, event_no=9402, bib=alpha.entry_row.bib, height=D("1.80"), cell="XO")
    view = cp.live_standings(pent)
    row = next(r for r in view["rows"] if r["item"].pk == alpha.pk)
    hj = tables.points("F", "HJ", 1.80)
    assert row["cells"][1]["live"] and row["cells"][1]["points"] == hj
    assert row["total"] == tables.points("F", "60H", 8.60) + hj and row["place"] == 1 and view["done"] == 2
    page = client.get(reverse("lynx:online_event", args=[comp.pk, pent.pk])).content.decode()
    assert "Многоборье после 2 из 5 видов" in page and str(row["total"]) in page


def test_part_protocol_by_heats_wind_on_top_and_start_time(pent, admin_client):
    """Вера Епимашко 11.12.2026: у вида многоборья дата и время, бег по забегам с ветром над забегом, колонки
    «Ветер» нет там, где ветра нет."""
    items = list(_items(pent).values())
    cp.save_part(pent, 1, {i.pk: {"result_value": D("8.40") + n, "heat": 1 + n // 2, "wind": D("0.5")}
                           for n, i in enumerate(items)})
    cp.save_part(pent, 2, {i.pk: {"result_value": D("1.70")} for i in items})
    url = reverse("protocols:combined", args=[pent.pk])
    admin_client.post(url + "?part=2", {"part": 2, "start": "11:30", **{f"r-{i.pk}": "1.70" for i in items}})
    pent.refresh_from_db()
    assert pent.combined_times[1] == "2027-01-20 11:30" and cp.part_start(pent, 2).hour == 11
    assert cp.parse_times(["21.01 9:05", "x"], date(2027, 1, 20)) == ["2027-01-21 09:05", ""]
    from apps.protocols import views

    block = views._event_block(pent)
    block["heats"] = list(block["heats"])
    views._prepare_results(block)
    views._results_sections(block, None)
    titles = [s["title"] for s in block["sections"][1:]]
    assert titles == ["1. 60 м с/б", "2. Высота"]                     # манеж: ветра нет, забеги одной таблицей
    hj = block["sections"][2]
    assert hj["heat"].start_at.hour == 11 and "Ветер" not in [c.head for c in hj["table"].cols]
    assert "ветер" not in str(block["sections"][0]["table"].rows[0]["cells"][3]["v"])   # в манеже строки «ветер» нет
