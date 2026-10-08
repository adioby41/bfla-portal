"""Разбор потока FieldLynx по настоящим записям (08.10.2026): прыжок в длину, высота, молот, таймер."""

from decimal import Decimal as D
from pathlib import Path

from apps.lynx.services import field_stream as fs

FIX = Path(__file__).parent / "fixtures/lynx"


def _frames(name: str, chunk: int = 4096):
    decoder = fs.StreamDecoder()
    data = (FIX / name).read_bytes()
    out = []
    for i in range(0, len(data), chunk):
        out += decoder.feed(data[i:i + chunk])
    return out


def _rows(name, **kw):
    return [r for r in (fs.parse_frame(f) for f in _frames(name, **kw)) if isinstance(r, fs.FieldRow)]


def test_frames_are_independent_of_chunking():
    whole = _frames("fieldlynx_stream_field_events.bin", chunk=10**9)
    assert len(whole) == len(_frames("fieldlynx_stream_field_events.bin", chunk=333)) == 406
    assert len(_frames("fieldlynx_stream_field_events.bin", chunk=1)) == 406      # даже по байту


def test_field_rows_fields_and_events():
    rows = _rows("fieldlynx_stream_field_events.bin")
    assert len(rows) == 117 and {r.event_no for r in rows} == {13, 15, 19}
    graves = [r for r in rows if r.name == "Starlie Graves" and r.event_no == 15]
    called = graves[0]
    assert called.called and (called.bib, called.attempt, called.place) == (121, 1, None)
    first = next(r for r in graves if r.mark == "11.11")
    assert (first.place, first.attempt, first.wind) == (1, 1, "")                       # NW: ветра ещё нет
    assert next(r for r in graves if r.mark == "11.11" and r.wind).wind == "+1.3"       # ветер пришёл следом
    assert next(r for r in rows if r.mark == "X" and r.wind == "+2.4").name == "Starlie Graves"
    assert any(r.mark == "-" for r in rows) and all(not r.official for r in rows)


def test_hammer_places_follow_attempts():
    hammer = [r for r in _rows("fieldlynx_stream_field_events.bin") if r.event_no == 19 and r.mark]
    best = {}
    for r in hammer:
        best[r.name] = r
    assert {n: (r.mark, r.attempt) for n, r in best.items()} == {
        "Tara Crozier": ("11.00", 3), "Bethany Hart": ("12.00", 3), "Дима Димович": ("13.00", 3)}
    assert best["Дима Димович"].place == 1 and best["Tara Crozier"].place == 3


def test_high_jump_height_and_cells():
    rows = [r for r in _rows("fieldlynx_stream_field_events.bin") if r.event_no == 13]
    marks = [(r.name, r.attempt, fs.split_height(r.mark)) for r in rows if r.name == "Nakeitra Jones"]
    assert (("Nakeitra Jones", 1, (D("2.25"), ""))) in marks                 # вызвана на высоту, попыток ещё нет
    assert ("Nakeitra Jones", 3, (D("2.15"), "XXO")) in marks
    assert fs.split_height("2.20 ---") == (D("2.20"), "---") and fs.split_height("2.10 XO") == (D("2.10"), "XO")
    assert fs.split_height("11.11") == (D("11.11"), "") and fs.split_height("X") == (None, "")


def test_horizontal_mark_values():
    assert fs.horizontal_mark("11.11") == (D("11.11"), "")
    assert fs.horizontal_mark("X") == (None, "X") and fs.horizontal_mark("-") == (None, "-")
    assert fs.parse_wind("+1.3") == D("1.3") and fs.parse_wind("") is None and fs.parse_wind("-9.4") == D("-9.4")


def test_timer_frames_from_board_port():
    frames = _frames("fieldlynx_board_attempt_timer.bin")
    rows = [fs.parse_frame(f) for f in frames]
    assert len(rows) == 218 and all(isinstance(r, fs.TimerRow) for r in rows)
    assert rows[0].seconds == 59 and rows[3].seconds == 120 and rows[-1].seconds == 0
