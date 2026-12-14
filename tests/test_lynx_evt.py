"""lynx.evt: построчное совпадение с файлом eTiming чемпионата РБ 2026."""

from datetime import date, datetime
from pathlib import Path

from apps.lynx.services.evt import EvtAthlete, EvtHeat, EvtRelayTeam, athlete_line, heat_line, render_evt

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "lynx"


def _parse_reference(text: str) -> list[EvtHeat]:
    """Данные из эталонного файла: всё, что нужно генератору, без готовых строк."""
    heats: list[EvtHeat] = []
    for line in text.splitlines():
        cells = line.split(",")
        if cells[0]:
            heats.append(EvtHeat(
                event_number=int(cells[0]), round=int(cells[1]), heat=int(cells[2]), name=cells[3],
                start=datetime.strptime(cells[4], "%d.%m.%Y %H.%M"), competition_id=int(cells[9]),
            ))
        else:
            heats[-1].athletes.append(EvtAthlete(
                bib=int(cells[1]), position=int(cells[2]), last_name=cells[3], first_name=cells[4],
                affiliation=cells[5], birth_date=datetime.strptime(cells[12], "%d.%m.%Y").date(),
            ))
    return heats


def test_render_matches_etiming_2026_byte_for_byte():
    reference = (FIXTURES / "etiming_chempionat_RB_2026.evt").read_bytes()
    heats = _parse_reference(reference.decode("utf-8"))
    assert len(heats) == 5  # 10000 м мужчины и женщины, ходьба 10 и 20 км, 100 м десятиборья
    assert render_evt(heats).encode("utf-8") == reference


def test_track_heat_line_round_and_key():
    heat = EvtHeat(event_number=12, round=1, heat=2, name="Бег 60", start=datetime(2027, 1, 14, 9, 5),
                   competition_id=3)
    assert heat_line(heat) == "12,1,2,Бег 60,14.01.2027 09.05,,,,,3,12-1-2,,,,,,,,"


def test_field_event_lines_like_fieldlynx_files():
    heat = EvtHeat(event_number=58, round=3, heat=1, name="Метание молота Девушки",
                   start=datetime(2026, 7, 18, 9, 35), competition_id=66, field_prefix="L", field_code="HT")
    assert heat_line(heat) == "58,3,1,#L Метание молота Девушки,,1,18.07.2026 09.35,,,,,,"
    assert heat_line(heat, etiming=True) == "58,3,1,#L66 Метание молота Девушки,HT1,1,18.07.2026 09.35,,,,,,"
    vertical = EvtHeat(event_number=82, round=3, heat=1, name="Прыжок с шестом Юниоры",
                       start=datetime(2026, 7, 18, 13, 5), competition_id=66, field_prefix="H", field_code="PV")
    assert heat_line(vertical).startswith("82,3,1,#H Прыжок с шестом Юниоры,,1,")
    line = athlete_line(EvtAthlete(120, 1, "Щербенок", "Вероника", "Беларусь", date(2009, 3, 13)))
    assert line == ",120,1,Щербенок,Вероника,Беларусь,,,,,,,13.03.2009,,,,,"


def test_relay_team_line():
    line = athlete_line(EvtRelayTeam(bib=321, lane=4, name="Россия 1", affiliation="Россия"))
    assert line.startswith(",321,4,Россия 1,,Россия,")
    assert len(line.split(",")) == 18


def test_commas_in_names_do_not_break_columns():
    line = athlete_line(EvtAthlete(1, 1, "Иванов, мл.", "Иван", "Брестская"))
    assert len(line.split(",")) == 18
