"""Разряды: пороги из судейского xlsm, совпадение с эталонами Чемпионата РБ 2026."""

import json
from decimal import Decimal as D
from pathlib import Path

from django.urls import reverse

from apps.protocols.models import HeatEntry
from apps.scoring.services import ranks
from tests.test_start_lists import comp  # noqa: F401

FIXTURES = Path(__file__).parent / "fixtures"


ORDER = ["МСМК", "МС", "КМС", "1", "2", "3", "1юн", "2юн"]


def _at_least(new: str, old: str) -> bool:
    """Нормы проекта ЕСК легче прежних: разряд за тот же результат не может стать ниже."""
    position = {rank: i for i, rank in enumerate(ORDER)}
    return position.get(new, 99) <= position.get(old, 99)


def test_100m_men_thresholds_from_esk_draft():
    """МСМК и МС по проекту ЕСК 2026 (10,24 и 10,74), КМС, I-III и юношеские по таблице проекта."""
    assert ranks.thresholds("100", "M", "SEN") == [
        ["МСМК", 10.24], ["МС", 10.74], ["КМС", 12.24], ["1", 12.84], ["2", 13.24], ["3", 13.84],
        ["1юн", 15.14], ["2юн", 15.64]]
    assert ranks.rank_for("100", "M", "SEN", D("10.24")) == "МСМК"
    assert ranks.rank_for("100", "M", "SEN", D("10.25")) == "МС"
    assert ranks.rank_for("100", "M", "SEN", D("12.24")) == "КМС"
    assert ranks.rank_for("100", "M", "SEN", D("13.84")) == "3"
    assert ranks.rank_for("100", "M", "SEN", D("20.00")) == ""
    assert ranks.rank_for("100", "M", "SEN", None) == ""
    assert ranks.rank_for("100", "F", "SEN", D("14.04")) == "КМС"
    assert ranks.rank_for("100", "F", "U16", D("18.24")) == "1юн"   # юношеские: у девушек своя колонка


def test_new_events_from_draft():
    assert ranks.rank_for("60", "M", "SEN", D("6.84")) == "МС"        # 60 м есть только в проекте ЕСК
    assert ranks.rank_for("60", "F", "SEN", D("7.24")) == "МСМК"
    assert ranks.rank_for("60сб", "M", "SEN", D("8.14")) == "МС"
    assert ranks.rank_for("200шт", "M", "SEN", D("21.94")) == "МС"    # шорт-трек отдельно
    assert ranks.rank_for("20000сх", "M", "SEN", D("4950")) == "МСМК"  # 1:22.30
    assert ranks.rank_for("10000сх", "M", "SEN", D("2490")) == "МС"    # у 10 км МСМК нет
    assert ranks.rank_for("10борье", "M", "SEN", D("8100")) == "МСМК"
    assert ranks.rank_for("5борье", "F", "SEN", D("3850")) == "МС"      # в проекте только шорт-трек


def test_field_thresholds_use_greater_or_equal_and_cm_to_m():
    assert ranks.rank_for("длина", "M", "SEN", D("7.60")) == "МС"
    assert ranks.rank_for("длина", "M", "SEN", D("7.59")) == "КМС"
    assert ranks.rank_for("длина", "M", "SEN", D("6.20")) == "КМС"  # КМС по проекту ЕСК: 6,20
    assert ranks.rank_for("длина", "M", "SEN", D("5.60")) == "1"    # I разряд: 5,60
    assert ranks.rank_for("высота", "M", "SEN", D("2.14")) == "МС"  # в старой таблице 212 см
    assert ranks.rank_for("ядро", "M", "SEN", D("17.50")) == "МС"
    assert ranks.rank_for("ядро", "M", "SEN", D("20.30")) == "МСМК"


def test_thresholds_are_monotonic():
    higher = {"высота", "шест", "длина", "тройной", "ядро", "диск", "копье", "молот"}
    for sheet, by_sex in ranks._table().items():
        for sex, events in by_sex.items():
            for key, rows in events.items():
                values = [v for _, v in rows]
                better_first = higher if key in higher or "борье" in key else None
                ordered = values == sorted(values, reverse=bool(better_first))
                assert ordered, (sheet, sex, key, rows)


def test_event_keys():
    assert ranks.event_key("run-100", "run", 100) == "100"
    assert ranks.event_key("hurdles-110", "hurdles", 110) == "110сб"
    assert ranks.event_key("steeple-3000", "steeple", 3000) == "3000сп"
    assert ranks.event_key("walk-20km", "walk", 20000) == "20000сх"
    assert ranks.event_key("walk-5km", "walk", 5000) == "5000сх"
    assert ranks.event_key("combined-10", "combined", None) == "10борье"
    assert ranks.event_key("combined-7-sh", "combined", None, short_track=True) == "7борьешт"
    assert ranks.event_key("long-jump", "jump_h", None) == "длина"
    assert ranks.event_key("run-200-sh", "run", 200, short_track=True) == "200шт"
    assert ranks.event_key("relay", "relay", None) is None


def test_age_sheets_differ_for_throws():
    adult = ranks.thresholds("ядро", "M", "SEN")
    junior = ranks.thresholds("ядро", "M", "U20")
    assert adult != junior
    assert ranks.thresholds("100", "M", "U18") == ranks.thresholds("100", "M", "SEN")  # бег общий


def test_ranks_match_expected_100m_final():
    final = json.loads((FIXTURES / "expected_100m_men_2026.json").read_text(encoding="utf-8"))["final"]
    for row in final:
        assert _at_least(ranks.rank_for("100", "M", "SEN", D(str(row["result"]))), row["rank"]), row["name"]


def test_ranks_match_expected_long_jump():
    top = json.loads((FIXTURES / "expected_long_jump_men_2026.json").read_text(encoding="utf-8"))["scored_top8"]
    for row in top:
        assert _at_least(ranks.rank_for("длина", "M", "SEN", D(str(row["result"]))), row["rank"]), row["name"]


def test_rank_filled_on_entry(admin_client, comp):
    admin_client.post(reverse("protocols:build", args=[comp.pk]))
    lj = comp.events.get(discipline__code="long-jump")
    first = HeatEntry.objects.filter(heat__event=lj).first()
    admin_client.post(reverse("protocols:results", args=[lj.pk]), {f"m-{first.pk}-1": "7,60"})
    first.refresh_from_db()
    assert first.rank == "МС"
    run60 = comp.events.get(discipline__code="run-60")
    sprinter = HeatEntry.objects.filter(heat__event=run60).first()
    admin_client.post(reverse("protocols:results", args=[run60.pk]), {f"time-{sprinter.pk}": "6.80"})
    sprinter.refresh_from_db()
    assert sprinter.rank == "МС"  # 60 м: норма МС 6,84
