"""Итоговый протокол нового образца (09.12.2026): имя файла, сборник, публикация на «Информации» и в «Результатах»."""

from datetime import date
from decimal import Decimal as D
from types import SimpleNamespace

import pytest
from django.core.exceptions import ValidationError
from django.urls import reverse

from apps.accounts.models import Region
from apps.athletes.models import Athlete, Coach
from apps.protocols.models import HeatEntry, PublishedProtocol
from apps.protocols.services import result_doc, results_apply
from tests.test_start_lists import comp  # noqa: F401


def _results(admin_client, comp, confirm=True):
    admin_client.post(reverse("protocols:build", args=[comp.pk]))
    run = comp.events.get(discipline__code="run-60")
    for n, item in enumerate(HeatEntry.objects.filter(heat__event=run)):
        item.result_value = D("7") + D(n) / 100
        item.save()
    results_apply.recompute_event(run)
    if confirm:
        admin_client.post(reverse("protocols:confirm", args=[run.pk]))
    return run


def test_file_names_use_competition_code(comp):
    assert result_doc.file_code(comp) == f"C{comp.pk}"
    comp.file_code = "KARB26"
    assert result_doc.event_file_name(comp, "AT-60-M-f----.RS1..v1") == "KARB26_AT-60-M-f----.RS1..v1.pdf"
    assert result_doc.collection_file_name(comp, "RS") == "KARB26_AT-ALL.RS.pdf"
    assert result_doc.collection_file_name(comp, "SL", comp.start_date.isoformat()) == "KARB26_AT-DAY1.SL.pdf"
    comp.file_code = "karb 26"
    with pytest.raises(ValidationError):
        comp.full_clean()


def test_event_results_pdf_downloads_under_new_name(db, admin_client, comp):
    comp.file_code = "TEST27"
    comp.save()
    run = _results(admin_client, comp, confirm=False)
    response = admin_client.get(reverse("protocols:event_results_pdf", args=[run.pk]))
    disposition = response["Content-Disposition"]
    assert disposition.startswith("attachment;") and "TEST27_AT-60-M-" in disposition and ".RS1..v1.pdf" in disposition
    assert response.content.startswith(b"%PDF")


def test_collection_has_cover_tech_page_and_roster(db, admin_client, comp):
    run = _results(admin_client, comp)
    coach = Coach.objects.create(last_name="Тренеров", first_name="Пётр", middle_name="Ильич")
    HeatEntry.objects.filter(heat__event=run).first().athlete.current_coaches.add(coach)
    response = admin_client.get(reverse("protocols:competition_results_pdf", args=[comp.pk]))
    assert response["Content-Disposition"].endswith(f"C{comp.pk}_AT-ALL.RS.pdf")
    from io import BytesIO

    from pypdf import PdfReader

    text = "".join(p.extract_text() for p in PdfReader(BytesIO(response.content)).pages).lower().replace(" ", "")
    for part in ("итоговыепротоколы", "техническаяинформация", "комплектовнаград", "содержание",
                 "списокучастников", "тренеров"):
        assert part in text, part


def test_public_protocol_only_for_confirmed_events(db, admin_client, client, comp, django_capture_on_commit_callbacks):
    from apps.protocols.services import published

    comp.published = True
    comp.save()
    run = _results(admin_client, comp, confirm=False)
    url = reverse("protocols:public_event_protocol", args=[comp.pk, run.pk])
    with django_capture_on_commit_callbacks() as callbacks:
        admin_client.post(reverse("protocols:confirm", args=[run.pk]))
    assert callbacks                                         # сборка PDF запускается в фоне после утверждения
    # пока файл не собран: ссылки нет, по адресу 404 (без сборки на лету)
    assert client.get(url).status_code == 404
    info = client.get(reverse("competitions:detail", args=[comp.pk])).content.decode()
    assert reverse("protocols:public_collection", args=[comp.pk]) not in info
    assert "Итоговый протокол" not in client.get(reverse("competitions:detail", args=[comp.pk]),
                                                    {"tab": "results"}).content.decode()
    assert published.build_competition(comp) == 2           # вид и сборник
    assert published.build_competition(comp) == 0           # ничего не поменялось: не пересобирает
    response = client.get(url)
    body = b"".join(response.streaming_content)
    assert response.status_code == 200 and response["Content-Disposition"].startswith("attachment;")
    assert PublishedProtocol.objects.get(event=run).size == len(body)
    # правка результата после утверждения: файл пересобирается с новым номером
    item = HeatEntry.objects.filter(heat__event=run).first()
    item.result_value = D("6.50")
    item.save()
    results_apply.recompute_event(run)
    assert published.build_competition(comp) == 2
    assert ".RS2..v1.pdf" in client.get(url)["Content-Disposition"]
    info = client.get(reverse("competitions:detail", args=[comp.pk])).content.decode()
    assert "Итоговые протоколы" in info and " KB<" in info and url not in info     # одна общая плитка
    assert reverse("protocols:public_collection", args=[comp.pk]) in info
    results = client.get(reverse("competitions:detail", args=[comp.pk]), {"tab": "results"}).content.decode()
    assert "Официальные результаты" in results and "Итоговый протокол" in results and url in results and f"{url}?view=1" in results
    assert client.get(reverse("protocols:public_collection", args=[comp.pk])).status_code == 200
    # утверждение снято: файл вида убирается
    admin_client.post(reverse("protocols:confirm", args=[run.pk]), {"action": "withdraw"})
    published.build_competition(comp)
    assert not PublishedProtocol.objects.filter(competition=comp).exists()
    assert client.get(url).status_code == 404


def test_records_strip_labels(comp):
    event = SimpleNamespace(competition=comp, age_group=SimpleNamespace(category="SEN"))
    box = [{"label": "Рекорд РБ", "result": "6.50", "holder": "Иванов Иван", "date": "01.02.1994"},
           {"label": "Лучший результат сезона", "result": "6.60", "holder": "Петров Пётр", "date": ""},
           {"label": "Рекорд турнира", "result": "6.62", "holder": "Сидоров", "date": "2020"}]
    strip = result_doc.records_strip(event, box)
    assert [r["label"] for r in strip] == ["Рекорд РБ", "Рекорд чемпионата", "Лидер сезона"]
    assert strip[0]["holder"] == "Иванов Иван, 1994" and strip[2]["holder"] == "Петров Пётр"
    comp.level = "cup"
    assert result_doc.records_strip(event, box)[1]["label"] == "Рекорд турнира"
    assert result_doc.records_strip(event, [{"label": "Рекорд РБ", "result": "—", "holder": "", "date": ""}]) == []


def test_implement_badge_for_youth_throws(db, comp):
    from apps.competitions.models import AgeGroup, CompetitionEvent, Discipline

    u16 = AgeGroup.objects.create(competition=comp, category="U16", birth_year_from=2012, birth_year_to=2013)
    shot = CompetitionEvent.objects.create(competition=comp, discipline=Discipline.objects.get(code="shot-put"),
                                           age_group=u16, sex="F")
    assert result_doc.implement_badge(shot) == "ядро 3 кг"
    shot.implement = "600 г"
    assert result_doc.implement_badge(shot) == "ядро 600 г"
    adult = CompetitionEvent.objects.create(competition=comp, discipline=Discipline.objects.get(code="shot-put"),
                                            age_group=comp.age_groups.get(category="SEN"), sex="M")
    assert result_doc.implement_badge(adult) == ""


def test_participants_dual_region_listed_in_both(db, comp):
    regions = {r.name: r for r in Region.objects.all()}
    a = Athlete.objects.create(last_name="Двойной", first_name="Иван", sex="M", birth_date=date(2001, 1, 1),
                               region=regions["Минская"], region2=regions["г.Минск"])
    item = SimpleNamespace(athlete=a, athlete_id=a.pk, is_relay=False, place=1, result="7.00", record=False,
                           affiliation="Минская-г.Минск", entry_row=SimpleNamespace(bib=5, team=""))
    block = {"event": SimpleNamespace(short_label="60 м М", discipline=SimpleNamespace(group="run")), "overall": [item]}
    teams = {t["team"]: t["rows"] for t in result_doc.participants([block], comp)}
    assert "Минская-г.Минск" not in teams
    assert teams["Минская"][0]["tag"] == "также г.Минск"
    assert teams["г.Минск"][0]["tag"] == "2-я область, основная Минская"


def test_attempts_best_bold_and_wind_on_fouls():
    """Дима 11.12.2026: ветер при заступе тоже пишется."""
    item = SimpleNamespace(attempts=[{"m": "X", "w": "+0.3"}, {"m": "7.10", "w": "+1.1"}, {"m": "-", "w": ""}],
                           result="7.10")
    cells = result_doc.attempt_cells(item)
    assert cells[0] == {"m": "X", "w": "+0.3", "cls": "att x"}
    assert cells[1]["cls"] == "att best" and cells[2]["m"] == "–" and cells[5]["m"] == ""


def test_no_place_order_nm_dnf_dq_dns():
    rows = [SimpleNamespace(place=None, status="DNS", result="DNS", position=1),
            SimpleNamespace(place=None, status="DQ", result="DQ", position=2),
            SimpleNamespace(place=2, status="", result="7.10", position=3),
            SimpleNamespace(place=None, status="", result="NM", position=4),
            SimpleNamespace(place=None, status="DNF", result="DNF", position=5),
            SimpleNamespace(place=1, status="", result="7.00", position=6)]
    assert [r.result for r in sorted(rows, key=result_doc.order_key)] == ["7.00", "7.10", "NM", "DNF", "DQ", "DNS"]


def test_tech_stats_countries_only_when_several(db):
    regions = {r.name: r for r in Region.objects.all()}
    foreign = Region.objects.filter(kind=Region.Kind.COUNTRY).exclude(name="Беларусь").first()
    a = Athlete.objects.create(last_name="А", first_name="А", sex="M", birth_date=date(2001, 1, 1), region=regions["Минская"])
    item = lambda x: SimpleNamespace(athlete_id=x.pk, place=1, affiliation="", record=False)
    block = lambda xs: {"event": SimpleNamespace(discipline=SimpleNamespace(group="run")), "overall": [item(x) for x in xs]}
    assert "Стран" not in dict(result_doc.tech_stats([block([a])]))
    if foreign:
        b = Athlete.objects.create(last_name="Б", first_name="Б", sex="M", birth_date=date(2001, 1, 1), region=foreign)
        assert dict(result_doc.tech_stats([block([a, b])]))["Стран"] == 2


def test_record_mark_by_age_group():
    ev = lambda cat: SimpleNamespace(age_group=SimpleNamespace(category=cat))  # noqa: E731
    assert result_doc.record_mark(ev("SEN")) == "NR"
    assert result_doc.record_mark(ev("U18")) == "NRU18"
    assert result_doc.record_mark(ev("U16")) == "NRU18"
    assert result_doc.record_legend("NRU20") == "рекорд Беларуси U20"


def test_grid_same_columns_in_summary_and_heats():
    grid = result_doc.Grid(team=True, reaction=True, rounds=2)
    b = {"has_lanes": True}
    head, tail = result_doc._base_cols(b, grid, lane=True)
    mid = result_doc._mid_cols(grid)
    assert sum(c.width for c in mid) == grid.mid
    assert [c.head for c in tail] == ["Разр.", "Уч.", "Очки"]


def test_hundredths_with_thousandths_in_brackets():
    assert result_doc.hundredths_text("7.873") == "7.88 (.873)"
    assert result_doc.hundredths_text("7.880") == "7.88 (.880)"
    assert result_doc.hundredths_text("1:52.995") == "1:53.00 (.995)"
    assert result_doc.hundredths_text("59.999") == "60.00 (.999)"
    assert result_doc.hundredths_text("7.88") == "7.88"
    item = SimpleNamespace(result="7.873", status="", status_note="", thousandths=True)
    assert str(result_doc.result_cell(item)).startswith("7.88<span")
    dq = SimpleNamespace(result="DQ", status="DQ", status_note="TR16.8")
    assert "TR16.8" in str(result_doc.result_cell(dq))


def test_relay_lane_head():
    ev = lambda d: SimpleNamespace(discipline=SimpleNamespace(distance_m=d))  # noqa: E731
    assert result_doc.relay_lane_head({"has_lanes": False, "event": ev(800)}) == "Дор"
    assert result_doc.relay_lane_head({"has_lanes": False, "event": ev(3200)}) == "Пор"


def test_collection_toc_links_go_to_pages(db, admin_client, comp):
    from io import BytesIO

    from pypdf import PdfReader

    _results(admin_client, comp)
    response = admin_client.get(reverse("protocols:competition_results_pdf", args=[comp.pk]))
    reader = PdfReader(BytesIO(response.content))
    dests = []
    for page in reader.pages:
        for ref in page.get("/Annots") or []:
            annot = ref.get_object()
            assert "toc.invalid" not in str(annot.get("/A", ""))
            if "/Dest" in annot:
                dests.append(reader.get_page_number(annot["/Dest"][0].get_object()))
    assert dests and min(dests) >= 2
    assert reader.outline


def test_collection_event_order():
    from datetime import datetime

    def ev(code, group, dist=None, sex="M", age="SEN", pk=1):
        return SimpleNamespace(discipline=SimpleNamespace(code=code, group=group, distance_m=dist), sex=sex,
                               age_group=SimpleNamespace(category=age), start_at=datetime(2026, 1, 1), pk=pk)

    events = [ev("combined-7", "combined"), ev("discus", "throw"), ev("hammer", "throw"), ev("long-jump", "jump_h"),
              ev("relay-4x200-sh", "relay", 800), ev("walk-5000", "walk", 5000), ev("steeple-2000", "steeple", 2000),
              ev("hurdles-60", "hurdles", 60), ev("run-3000", "run", 3000), ev("run-800", "run", 800),
              ev("run-60", "run", 60, "F", "U16"), ev("run-60", "run", 60, "F", "U18"), ev("run-60", "run", 60, "M", "U16"),
              ev("pole-vault", "jump_v"), ev("triple-jump", "jump_h"), ev("high-jump", "jump_v"), ev("shot-put", "throw"),
              ev("javelin", "throw")]
    got = [(e.discipline.code, e.sex, e.age_group.category) for e in sorted(events, key=result_doc.event_order_key)]
    assert [g[0] for g in got] == ["run-60", "run-60", "run-60", "run-800", "run-3000", "hurdles-60", "steeple-2000",
                                   "walk-5000", "relay-4x200-sh", "long-jump", "triple-jump", "high-jump", "pole-vault",
                                   "shot-put", "hammer", "javelin", "discus", "combined-7"]
    assert got[:3] == [("run-60", "M", "U16"), ("run-60", "F", "U18"), ("run-60", "F", "U16")]


def test_site_filter_hundredths():
    from apps.protocols.templatetags.protocol_tags import hundredths

    assert str(hundredths("7.873")).startswith("7.88 <span")
    assert hundredths("7.87") == "7.87" and hundredths("6.50") == "6.50" and hundredths(None) == ""


def test_status_notes_dq_rule_and_medical_withdrawal():
    """DQ с пунктом правил, DNF/DNS по справке врача «(спр)» — как в протоколах ЧРБ 2026."""
    from types import SimpleNamespace

    from apps.protocols.services.result_doc import result_cell, status_note_text

    assert status_note_text("DQ", "TR16.8") == "TR16.8"
    assert status_note_text("DNF", "спр") == "(спр)" and status_note_text("DNS", "(спр)") == "(спр)"
    assert status_note_text("", "спр") == ""
    item = SimpleNamespace(result="DNF", status="DNF", status_note="спр", record=False)
    assert "DNF" in result_cell(item) and "(спр)" in result_cell(item)


def test_view_param_opens_protocol_in_browser(client, monkeypatch):
    """?view=1 — открыть PDF в браузере (значок «глаз»), без него — скачать."""
    from types import SimpleNamespace

    from django.test import RequestFactory

    from apps.protocols import views

    row = SimpleNamespace(name="X.pdf", file=SimpleNamespace(open=lambda mode: __import__("io").BytesIO(b"%PDF")))
    rf = RequestFactory()
    assert views._published_file_response(row, rf.get("/x", {"view": "1"}))["Content-Disposition"].startswith("inline")
    assert views._published_file_response(row, rf.get("/x"))["Content-Disposition"].startswith("attachment")
