"""Разряды: пороги из судейского xlsm, совпадение с эталонами Чемпионата РБ 2026."""

import json
from decimal import Decimal as D
from pathlib import Path

from django.urls import reverse

from apps.protocols.models import HeatEntry
from apps.scoring.services import ranks
from tests.test_start_lists import comp  # noqa: F401

FIXTURES = Path(__file__).parent / "fixtures"


def test_100m_men_thresholds_from_claude_md():
    assert ranks.thresholds("100", "M", "SEN")[:6] == [
        ["МСМК", 10.25], ["МС", 10.75], ["КМС", 10.95], ["1", 11.45], ["2", 12.05], ["3", 12.95]]
    assert ranks.rank_for("100", "M", "SEN", D("10.25")) == "МСМК"
    assert ranks.rank_for("100", "M", "SEN", D("10.26")) == "МС"
    assert ranks.rank_for("100", "M", "SEN", D("12.95")) == "3"
    assert ranks.rank_for("100", "M", "SEN", D("16.00")) == ""
    assert ranks.rank_for("100", "M", "SEN", None) == ""


def test_field_thresholds_use_greater_or_equal_and_cm_to_m():
    assert ranks.rank_for("длина", "M", "SEN", D("7.55")) == "МС"
    assert ranks.rank_for("длина", "M", "SEN", D("7.54")) == "КМС"
    assert ranks.rank_for("высота", "M", "SEN", D("2.12")) == "МС"  # в таблице 212 см
    assert ranks.rank_for("ядро", "M", "SEN", D("17.50")) == "МС"


def test_event_keys():
    assert ranks.event_key("run-100", "run", 100) == "100"
    assert ranks.event_key("hurdles-110", "hurdles", 110) == "110сб"
    assert ranks.event_key("steeple-3000", "steeple", 3000) == "3000сп"
    assert ranks.event_key("walk-20km", "walk", 20000) == "20кмсх"
    assert ranks.event_key("walk-5km", "walk", 5000) == "5000сх"
    assert ranks.event_key("long-jump", "jump_h", None) == "длина"
    assert ranks.event_key("run-200-sh", "run", 200, short_track=True) is None
    assert ranks.event_key("relay", "relay", None) is None


def test_age_sheets_differ_for_throws():
    adult = ranks.thresholds("ядро", "M", "SEN")
    junior = ranks.thresholds("ядро", "M", "U20")
    assert adult != junior
    assert ranks.thresholds("100", "M", "U18") == ranks.thresholds("100", "M", "SEN")  # бег общий


def test_ranks_match_expected_100m_final():
    final = json.loads((FIXTURES / "expected_100m_men_2026.json").read_text(encoding="utf-8"))["final"]
    for row in final:
        assert ranks.rank_for("100", "M", "SEN", D(str(row["result"]))) == row["rank"], row["name"]


def test_ranks_match_expected_long_jump():
    top = json.loads((FIXTURES / "expected_long_jump_men_2026.json").read_text(encoding="utf-8"))["scored_top8"]
    for row in top:
        assert ranks.rank_for("длина", "M", "SEN", D(str(row["result"]))) == row["rank"], row["name"]


def test_rank_filled_on_entry(admin_client, comp):
    admin_client.post(reverse("protocols:build", args=[comp.pk]))
    lj = comp.events.get(discipline__code="long-jump")
    first = HeatEntry.objects.filter(heat__event=lj).first()
    admin_client.post(reverse("protocols:results", args=[lj.pk]), {f"m-{first.pk}-1": "7,60"})
    first.refresh_from_db()
    assert first.rank == "МС"
    # у 60 м в таблице судейского файла порогов нет
    run60 = comp.events.get(discipline__code="run-60")
    sprinter = HeatEntry.objects.filter(heat__event=run60).first()
    admin_client.post(reverse("protocols:results", args=[run60.pk]), {f"time-{sprinter.pk}": "6.80"})
    sprinter.refresh_from_db()
    assert sprinter.rank == ""
