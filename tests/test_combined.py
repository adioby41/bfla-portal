from apps.scoring.services import combined as c


def test_points_examples_from_iaaf_book():
    assert c.points("M", "100", 10.40) == 999
    assert c.points("M", "100", 10.4, manual=True) == 942


def test_edmonton_2001_heptathlon_prokhorova():
    # протокол чемпионата мира 2001: 100мб 13.77 = 1011, высота 1.88 = 1080, ядро 13.15 = 737, 200 м 23.73 = 1007,
    # длина 6.61 = 1043, копьё 50.73 = 874, 800 м 2:11.53 = 942, итого 6694
    marks = {"100H": "13.77", "HJ": 1.88, "SP": 13.15, "200": "23.73", "LJ": 6.61, "JT": 50.73, "800": "2:11.53"}
    res = c.running_totals("F", "HEP_F", marks)
    assert [r.points for r in res] == [1011, 1080, 737, 1007, 1043, 874, 942]
    assert [r.total for r in res][-1] == 6694 and res[2].total == 2828


def test_missing_and_bad_marks_give_zero():
    assert c.points("M", "SP", 1.0) == 0 and c.points("M", "1500", "9:00.00") == 0 and c.points("M", "SP", None) == 0
    res = c.running_totals("M", "DEC_M", {"100": 11.0})
    assert res[0].total == res[-1].total > 0 and res[1].points == 0


def test_edmonton_2001_decathlon_dvorak():
    marks = {"100": "10.62", "LJ": 8.07, "SP": 16.57, "HJ": 2.00, "400": "47.74", "110H": "13.80", "DT": 45.51,
             "PV": 5.00, "JT": 68.53}
    res = c.running_totals("M", "DEC_M", marks)
    assert [r.points for r in res][:9] == [947, 1079, 886, 803, 922, 1000, 777, 910, 867]
    assert res[8].total == 8191
