from apps.scoring.services import wa


def test_known_scores_and_lower_rule():
    assert wa.points("M", "run-100", "9.58") == 1356          # рекорд мира Болта
    assert wa.points("M", "run-100", "9.585") == 1352         # между 9,58 и 9,59 берётся меньшее
    assert wa.points("M", "run-100", "9.30") == 1400          # лучше таблицы: максимум
    assert wa.points("M", "run-100", "20.00") == 0 and wa.points("M", "run-100", None) == 0
    assert wa.points("M", "long-jump", 8.95) == 1346 and wa.points("M", "long-jump", 8.949) < 1346
    assert wa.points("M", "run-1500", "3:26.00") == 1302


def test_hand_timing_adds_024_for_100m_not_for_distance():
    auto, hand = wa.points("M", "run-100", "10.40"), wa.points("M", "run-100", "10.40", manual=True)
    assert hand == wa.points("M", "run-100", "10.64") < auto
    assert wa.points("M", "run-1500", "3:40.00", manual=True) == wa.points("M", "run-1500", "3:40.00")


def test_top_ranking_ties_and_limit():
    perf = [wa.Performance(f"А{i}", "Т", "M", "run-100", t) for i, t in enumerate(["10.50", "10.20", "10.20", "11.00"])]
    perf.append(wa.Performance("Ж", "Т", "F", "run-100", "11.00"))
    perf.append(wa.Performance("Без", "Т", "M", "run-100", None))
    rows = wa.top(perf, "M", limit=3)
    assert [r.place for r in rows] == [1, 1, 3] and len(rows) == 3 and rows[0].points > rows[2].points
    assert [r.perf.athlete for r in wa.top(perf, "F")] == ["Ж"]


def test_combined_events_tables():
    assert wa.points("M", "combined-10", 9747) == 1400 and wa.points("M", "combined-7-sh", 7265) == 1400
    assert wa.points("M", "combined-10", 9745) == 1399                       # между строками: меньшие очки
    assert wa.points("F", "combined-7", 7635) == 1400 and wa.points("F", "combined-5", 5589) == 1400
    assert wa.points("M", "combined-10", 8310) > wa.points("M", "combined-10", 8000) > 0


def test_road_running_points():
    from apps.scoring.services import wa
    assert wa.points("F", "marathon", 2 * 3600 + 23 * 60 + 52) == 1175
    assert wa.points("F", "half-marathon", 3600 + 10 * 60 + 57) == 1110
    assert wa.points("F", "road-10km", 36 * 60 + 3) == 935
    # миля на шоссе не перезаписала стадионную
    assert wa.points("M", "run-mile", 3 * 60 + 43.13) > 0
