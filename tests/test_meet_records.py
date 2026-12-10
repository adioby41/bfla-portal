"""Рекорды турнира (турнир памяти Карбышева): таблица из миграции, отметка MR, обновление рекорда, показ."""

from decimal import Decimal as D

import pytest
from django.urls import reverse

from apps.competitions.models import Competition, Discipline, MeetRecordSet
from apps.protocols.models import HeatEntry, MeetRecord
from apps.protocols.services import meet_records, results_apply
from tests.test_start_lists import comp  # noqa: F401

KARBYSHEV = "Международный турнир памяти Д.М. Карбышева"


def test_karbyshev_table_loaded_by_migration(db):
    record_set = MeetRecordSet.objects.get(name=KARBYSHEV)
    rows = MeetRecord.objects.filter(record_set=record_set)
    assert rows.count() == 58                                 # 2 эстафеты + 4 × 14 видов
    assert record_set.hand_timing_addition == D("0.40")
    hj = rows.get(sex="F", age_category="U16", discipline__code="high-jump")
    assert hj.result == "1.80" and hj.value == D("1.80")      # в таблице «180»
    relay = rows.get(sex="M", discipline__code="relay-4x200-sh")
    assert relay.age_category == "" and relay.value == D("91.32")
    assert rows.get(sex="M", age_category="U18", discipline__code="run-2000-sh").value == D("337.8")


def test_hand_time_gets_addition():
    run = Discipline(code="run-2000-sh", unit="time", group="run", distance_m=2000)
    rec = MeetRecord(discipline=run, result="5:37.8", value=D("337.8"))
    assert meet_records.is_hand_time(run, "5:37.8") and not meet_records.is_hand_time(run, "6:00.70")
    assert meet_records.comparable(rec, D("0.40")) == D("338.2")
    assert meet_records.comparable(rec, D("0")) == D("337.8")


@pytest.fixture
def meet(comp):
    record_set = MeetRecordSet.objects.create(name="Тестовый турнир", hand_timing_addition=D("0.40"))
    run60 = Discipline.objects.get(code="run-60")
    MeetRecord.objects.create(record_set=record_set, sex="M", age_category="SEN", discipline=run60, result="6.90",
                              athlete_name="Старый Рекордсмен", city="Тула", year=2014)
    # чужая группа и чужой пол не мешают
    MeetRecord.objects.create(record_set=record_set, sex="M", age_category="U16", discipline=run60, result="7.30",
                              athlete_name="Младший", city="Брест", year=2013)
    MeetRecord.objects.create(record_set=record_set, sex="F", age_category="SEN", discipline=run60, result="7.66",
                              athlete_name="Девушка", city="Тула", year=2010)
    comp.meet_records = record_set
    comp.published = True
    comp.save()
    return comp


def _run(admin_client, competition, times):
    admin_client.post(reverse("protocols:build", args=[competition.pk]))
    event = competition.events.get(discipline__code="run-60")
    items = list(HeatEntry.objects.filter(heat__event=event).order_by("pk"))
    for item, t in zip(items, times):
        item.result_value = D(t)
        item.save()
    results_apply.recompute_event(event)
    return event, items


def test_result_better_than_record_marked_and_becomes_record(admin_client, meet):
    event, items = _run(admin_client, meet, ["6.88", "6.90", "6.891", "7.20"])
    assert meet_records.record_for_event(event).athlete_name == "Старый Рекордсмен"
    marked = {i.pk: i.meet_record for i in HeatEntry.objects.filter(heat__event=event)}
    assert marked[items[0].pk] is True             # 6.88 лучше 6.90
    assert marked[items[1].pk] is False            # равный результат рекорд не обновляет
    assert marked[items[2].pk] is False            # 6.891 в протоколе 6.90: тоже равный
    assert marked[items[3].pk] is False
    new = MeetRecord.objects.get(competition=meet)
    assert new.result == "6.88" and new.heat_entry_id == items[0].pk and new.age_category == "SEN"
    assert new.athlete_name == items[0].athlete.full_name and new.year == meet.start_date.year
    # в таблице турнира теперь новый рекорд
    table = meet_records.table(meet.meet_records)
    sen = next(g for g in table[0]["groups"] if g["rows"][0].age_category == "SEN")
    assert [r.result for r in sen["rows"]] == ["6.88"]
    # исправили результат: отметка снята, рекорд снова старый
    item = HeatEntry.objects.get(pk=items[0].pk)
    item.result_value = D("6.95")
    item.save()
    results_apply.recompute_event(event)
    assert not HeatEntry.objects.get(pk=items[0].pk).meet_record
    assert not MeetRecord.objects.filter(competition=meet).exists()


def test_manual_time_gets_addition(admin_client, meet):
    event, items = _run(admin_client, meet, ["6.6"])
    item = HeatEntry.objects.get(pk=items[0].pk)
    item.manual = True
    item.save()
    results_apply.recompute_event(event)
    assert not HeatEntry.objects.get(pk=items[0].pk).meet_record   # 6.6 + 0.40 = 7.00 хуже 6.90


def test_later_competition_compares_with_new_record(admin_client, meet):
    _run(admin_client, meet, ["6.80"])
    nxt = Competition.objects.create(name="Следующий", city="Брест", season="indoor", meet_records=meet.meet_records,
                                     start_date=meet.start_date.replace(year=meet.start_date.year + 1),
                                     end_date=meet.end_date.replace(year=meet.end_date.year + 1),
                                     entries_deadline=meet.entries_deadline)
    group = nxt.age_groups.create(category="SEN")
    event = nxt.events.create(discipline=Discipline.objects.get(code="run-60"), age_group=group, sex="M")
    assert meet_records.record_for_event(event).result == "6.80"


def test_no_table_no_marks(admin_client, comp):
    event, items = _run(admin_client, comp, ["5.00"])
    assert not HeatEntry.objects.get(pk=items[0].pk).meet_record
    assert not MeetRecord.objects.filter(competition=comp).exists()


def test_meet_record_shown_in_protocol_profile_and_competition(admin_client, client, meet, monkeypatch):
    from apps.protocols import views as protocol_views
    from apps.protocols.services.pdf import PdfUnavailable

    def no_pdf(*args, **kwargs):
        raise PdfUnavailable("тест: страница для печати")

    monkeypatch.setattr(protocol_views, "render_pdf", no_pdf)
    event, items = _run(admin_client, meet, ["6.85"])
    html = admin_client.get(reverse("protocols:event_results_pdf", args=[event.pk])).content.decode()
    assert "Рекорд чемпионата" in html and "Старый Рекордсмен" in html  # чемпионат: «Рекорд чемпионата», не «турнира»
    assert '<span class="mark">MR</span>' in html and "MR рекорд чемпионата" in html
    start = admin_client.get(reverse("protocols:event_pdf", args=[event.pk])).content.decode()
    assert "Рекорд чемпионата" in start and "6.90" in start
    info = client.get(reverse("competitions:detail", args=[meet.pk]), {"tab": "info"}).content.decode()
    assert "Рекорды турнира" in info and "6.85" in info and "Девушка" in info
    profile = client.get(reverse("athletes:detail", args=[items[0].athlete_id])).content.decode()
    assert 'title="Рекорд турнира">MR</span>' in profile
    other = client.get(reverse("athletes:detail", args=[items[1].athlete_id])).content.decode()
    assert 'title="Рекорд турнира">MR</span>' not in other


def test_online_flag(meet):
    from apps.live.services.board import _official_flags
    from apps.lynx.services.marks import Benchmarks

    event = meet.events.get(discipline__code="run-60")
    bench = Benchmarks(event, [])
    assert bench.flags(None, D("6.89")) == ["MR"] and bench.flags(None, D("6.90")) == []
    item = HeatEntry(result_value=D("6.89"), meet_record=True)
    assert _official_flags(bench, item) == ["MR"]
