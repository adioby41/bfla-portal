"""Текущая высота планки в высоте и шесте (Рождественские старты 21.12.2026: прыгали 1.70, а писалось 1.55)."""
from apps.live.services.operator_input import bar_height

H = ["1.55", "1.60", "1.65", "1.70", "1.73"]


def test_no_show_does_not_hold_bar_at_start():
    # Жуменко не вышла (клетки пустые, DNS ещё не отмечен), остальные уже на 1.70
    entries = [
        ({"1.55": "O", "1.60": "O", "1.65": "XO", "1.70": "X"}, False),
        ({"1.55": "O", "1.60": "O", "1.65": "XXO", "1.70": "XX"}, False),
        ({"1.55": "O", "1.60": "O", "1.65": "XXX"}, False),
        ({}, False),
    ]
    assert bar_height(H, entries) == "1.70"


def test_skipped_height_without_dash_is_pass():
    entries = [({"1.55": "O", "1.60": "O"}, False), ({"1.65": "O"}, False), ({"1.55": "O", "1.60": "X"}, False)]
    # на 1.65 уже прыгнули, планка не опускается; у третьего 1.60 не закончена, но она ниже
    assert bar_height(H, entries) == "1.65"


def test_start_and_waiting():
    assert bar_height(H, [({}, False), ({"1.55": "-", "1.60": "-"}, False)]) == "1.55"
    # первая начинает на 1.55, вторая заявила начальную 1.65 (пропуски отмечены)
    entries = [({"1.55": "O"}, False), ({"1.55": "-", "1.60": "-"}, False)]
    assert bar_height(H, entries) == "1.60"


def test_everyone_finished():
    assert bar_height(H, [({"1.55": "O", "1.60": "XXX"}, False), ({}, True)]) is None
