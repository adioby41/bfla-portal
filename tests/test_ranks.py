"""Разряды: старая ЕСК (судейский xlsm) до 02.10.2026 и ЕСК в редакции постановления № 37 с 02.10.2026."""

import json
from datetime import date
from decimal import Decimal as D
from pathlib import Path

from django.urls import reverse

from apps.protocols.models import HeatEntry
from apps.scoring.services import ranks
from tests.test_start_lists import comp  # noqa: F401

FIXTURES = Path(__file__).parent / "fixtures"


ORDER = ["МСМК", "МС", "КМС", "1", "2", "3", "1юн", "2юн", "3юн"]
OLD = date(2026, 7, 20)   # Чемпионат РБ 2026 — старая ЕСК
NEW = date(2026, 10, 2)   # с публикации постановления № 37 — новая ЕСК


def test_esk_2026_track_values_from_document():
    """Сверка с таблицей раздела «Легкая атлетика» п. 2.1 (стр. 61–71), не с таблицей для глухих."""
    assert ranks.thresholds("100", "M", "SEN", NEW) == [
        ["МСМК", 10.24], ["МС", 10.74], ["КМС", 10.94], ["1", 11.44], ["2", 12.04], ["3", 12.94],
        ["1юн", 13.64], ["2юн", 14.44], ["3юн", 15.44]]
    assert ranks.rank_for("100", "M", "SEN", D("10.94"), NEW) == "КМС"
    assert ranks.rank_for("100", "M", "SEN", D("12.24"), NEW) == "3"      # у глухих это был бы КМС
    assert ranks.rank_for("100", "F", "SEN", D("12.54"), NEW) == "КМС"
    assert ranks.rank_for("400", "M", "SEN", D("49.74"), NEW) == "КМС"
    assert ranks.rank_for("800", "F", "SEN", D("135.34"), NEW) == "КМС"   # 2.15,34
    assert ranks.rank_for("1500шт", "M", "SEN", D("241.34"), NEW) == "КМС"
    assert ranks.rank_for("3000сп", "M", "SEN", D("565.34"), NEW) == "КМС"
    assert ranks.rank_for("5000сх", "F", "SEN", D("1470"), NEW) == "КМС"   # 24.30,0
    assert ranks.rank_for("10000схшт", "M", "SEN", D("2490"), NEW) == "МС"  # ходьба 10 000 м ш/т — 41.30,0
    assert ranks.rank_for("60", "M", "SEN", D("6.84"), NEW) == "МС"
    assert ranks.rank_for("60шт", "M", "SEN", D("7.04"), NEW) == "КМС"  # норм для помещения нет — стадион


def test_esk_2026_field_and_age_dependent():
    assert ranks.rank_for("длина", "M", "SEN", D("7.10"), NEW) == "КМС"
    assert ranks.rank_for("высота", "F", "SEN", D("1.70"), NEW) == "КМС"
    assert ranks.rank_for("ядро", "M", "SEN", D("15.00"), NEW) == "КМС"    # 7,26 кг
    assert ranks.rank_for("ядро", "M", "U20", D("17.00"), NEW) == "КМС"    # 6 кг
    assert ranks.rank_for("ядро", "M", "U18", D("18.00"), NEW) == "КМС"    # 5 кг
    assert ranks.rank_for("ядро", "M", "U16", D("17.00"), NEW) == "1"      # 4 кг: КМС нет
    assert ranks.rank_for("ядро", "M", "U14", D("13.00"), NEW) == "1юн"    # 3 кг
    assert ranks.rank_for("копье", "F", "U14", D("42.00"), NEW) == "1"     # 400 г
    assert ranks.rank_for("110сб", "M", "U18", D("14.44"), NEW) == "КМС"   # 0,914 м
    assert ranks.rank_for("100сб", "F", "SEN", D("15.14"), NEW) == "КМС"
    assert ranks.rank_for("10борье", "M", "U20", D("6500"), NEW) == "КМС"
    assert ranks.rank_for("7борье", "F", "U16", D("4800"), NEW) == "КМС"
    assert ranks.rank_for("ядро", "M", "SEN", D("20.30"), NEW) == "МСМК"


def test_old_esk_before_2026_10_02():
    assert ranks.thresholds("100", "M", "SEN", OLD)[:3] == [["МСМК", 10.25], ["МС", 10.75], ["КМС", 10.95]]
    assert ranks.rank_for("100", "M", "SEN", D("10.25"), OLD) == "МСМК"
    assert ranks.rank_for("100", "M", "SEN", D("10.25"), NEW) == "МС"
    assert ranks.rank_for("60", "M", "SEN", D("6.84"), OLD) == "МС"     # 60 м в старой таблице нет — из новой
    assert ranks.rank_for("100", "M", "SEN", D("10.25")) == "МС"         # без даты — действующая ЕСК


def test_thresholds_are_monotonic():
    higher = {"высота", "шест", "длина", "тройной", "ядро", "диск", "копье", "молот"}
    for path in (ranks.DATA, ranks.DATA_2026):
        for sheet, by_sex in ranks._load(path).items():
            for sex, events in by_sex.items():
                for key, rows in events.items():
                    values = [v for _, v in rows]
                    better_first = key in higher or "борье" in key
                    assert values == sorted(values, reverse=better_first), (path.name, sheet, sex, key, rows)


def _at_least(new: str, old: str) -> bool:
    position = {rank: i for i, rank in enumerate(ORDER)}
    return position.get(new, 99) <= position.get(old, 99)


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
    adult = ranks.thresholds("ядро", "M", "SEN", NEW)
    junior = ranks.thresholds("ядро", "M", "U20", NEW)
    assert adult != junior
    assert ranks.thresholds("100", "M", "U18") == ranks.thresholds("100", "M", "SEN")  # бег общий


def test_ranks_match_expected_100m_final():
    final = json.loads((FIXTURES / "expected_100m_men_2026.json").read_text(encoding="utf-8"))["final"]
    for row in final:
        assert _at_least(ranks.rank_for("100", "M", "SEN", D(str(row["result"])), OLD), row["rank"]), row["name"]


def test_ranks_match_expected_long_jump():
    top = json.loads((FIXTURES / "expected_long_jump_men_2026.json").read_text(encoding="utf-8"))["scored_top8"]
    for row in top:
        assert _at_least(ranks.rank_for("длина", "M", "SEN", D(str(row["result"])), OLD), row["rank"]), row["name"]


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


def test_implement_category():
    assert ranks.implement_category("60сб", "M", "91,4 см") == "U18"
    assert ranks.implement_category("60сб", "M", "91 см") == "U18"
    assert ranks.implement_category("копье", "M", "600 г") == "U16"
    assert ranks.implement_category("диск", "M", "1,5 кг") == "U18"
    assert ranks.implement_category("диск", "F", "1 кг") == "SEN"
    assert ranks.implement_category("молот", "F", "3 кг") == "U18"
    assert ranks.implement_category("60сб", "F", "76,2 см") == "U18"
    assert ranks.implement_category("копье", "M", "") is None
    assert ranks.implement_category("копье", "M", "91 см") is None   # единица не та
    assert ranks.implement_category("60", "M", "600 г") is None      # у бега снаряда нет


def test_hurdles_u16_boys_91cm_use_u18_norms():
    """Карбышев 2026: юноши 2012–13, 60 м с/б 91,4 см, 9,22 — 2 разряд (у 84 см было бы 3)."""
    cat = ranks.implement_category("60сб", "M", "91,4 см")
    assert ranks.rank_for("60сб", "M", cat, D("9.22"), NEW) == "2"
    assert ranks.rank_for("60сб", "M", "U16", D("9.22"), NEW) == "3"


def test_short_track_before_esk_2026_takes_better_of_stadium_and_short_track():
    """ЧРБ в помещении 20.02.2026: 200 м 21,66 — МС по шорт-треку (новая ЕСК), хотя по стадиону старой КМС."""
    from datetime import date
    from decimal import Decimal

    from apps.scoring.services import ranks

    on = date(2026, 2, 20)
    assert ranks.rank_for("200", "M", "SEN", Decimal("21.66"), on) == "КМС"
    assert ranks.rank_for("200шт", "M", "SEN", Decimal("21.66"), on) == "МС"
