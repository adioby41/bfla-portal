"""Правила заявки (ТЗ «Проверки при заявке», «Допуск и состав по положению»)."""

from datetime import date, datetime
from decimal import Decimal

import pytest

from apps.entries.services.validation import (
    K,
    L,
    VK,
    AgeGroupInfo,
    AthleteInfo,
    CompetitionRules,
    DocInfo,
    EventInfo,
    RowInfo,
    age_participations,
    parse_result,
    validate_entry,
)

START = date(2027, 1, 16)
DEADLINE = datetime(2027, 1, 12, 18, 0)
BEFORE = datetime(2027, 1, 10, 12, 0)
AFTER = datetime(2027, 1, 13, 9, 0)

U16 = AgeGroupInfo("U16", 2012, 2013)
U18 = AgeGroupInfo("U18", 2010, 2011)
U20 = AgeGroupInfo("U20", 2008, 2009)
U23 = AgeGroupInfo("U23", 2005, 2007)
SEN = AgeGroupInfo("SEN", None, None)


def docs(until=date(2027, 12, 31)):
    return [DocInfo("license", None, until), DocInfo("nada", None, until)]


def athlete(id=1, sex="M", born=date(2010, 5, 1), **kw):
    kw.setdefault("documents", docs())
    kw.setdefault("has_coach", True)
    kw.setdefault("has_school", True)
    return AthleteInfo(id=id, sex=sex, birth_date=born, **kw)


def event(id=1, group=U18, sex="M", name="60 м", **kw):
    kw.setdefault("start", datetime(2027, 1, 16, 9 + id, 0))
    return EventInfo(id=id, name=name, sex=sex, age_group=group, unit=kw.pop("unit", "time"), **kw)


def rules(**kw):
    kw.setdefault("start_date", START)
    kw.setdefault("deadline", DEADLINE)
    return CompetitionRules(**kw)


def row(id, ath=1, ev=1, part=K, org=10, result="7.25", **kw):
    return RowInfo(id=id, athlete_id=ath, event_id=ev, participation=part, organization_id=org, seed_result=result, **kw)


def run(rows, athletes, events, now=BEFORE, other_rows=(), **rule_kw):
    return validate_entry(
        rows=rows,
        athletes={a.id: a for a in athletes},
        events={e.id: e for e in events},
        rules=rules(**rule_kw),
        now=now,
        other_rows=list(other_rows),
    )


def codes(issues, row_id=None):
    return sorted(i.code for i in issues if row_id is None or i.row_id == row_id)


# --- возраст -------------------------------------------------------------


@pytest.mark.parametrize(
    "born, group, expected",
    [
        (date(2010, 3, 1), U18, {K, L, VK}),  # своя группа
        (date(2012, 3, 1), U18, {L}),  # U16 в U18 только лично
        (date(2014, 3, 1), U16, {L}),  # U14 в U16 только лично
        (date(2010, 3, 1), U20, {L}),  # U18 в U20 только лично
        (date(2013, 3, 1), U20, set()),  # U16 в U20 нельзя
        (date(2008, 3, 1), U23, {K, L, VK}),  # юниор за команду среди молодёжи
        (date(2008, 3, 1), SEN, {K, L, VK}),  # и среди взрослых
        (date(2008, 3, 1), U18, {VK}),  # старше группы: только вне конкурса
    ],
)
def test_age_participations(born, group, expected):
    allowed, _ = age_participations(born, group, competition_year=2027)
    assert allowed == expected


def test_younger_athlete_in_team_is_error_but_personal_is_ok():
    young = athlete(born=date(2012, 3, 1))
    assert "age_team" in codes(run([row(1, part=K)], [young], [event()]))
    assert codes(run([row(1, part=L)], [young], [event()])) == []


def test_athlete_too_young_for_group_is_error():
    assert codes(run([row(1, part=L)], [athlete(born=date(2013, 3, 1))], [event(group=U20)])) == ["age"]


def test_older_athlete_only_out_of_competition():
    old = athlete(born=date(2008, 3, 1))
    assert codes(run([row(1, part=K)], [old], [event()])) == ["age_older"]
    assert codes(run([row(1, part=VK)], [old], [event()])) == []


# --- пол, статус, тренер -----------------------------------------------


def test_sex_mismatch():
    assert codes(run([row(1)], [athlete(sex="F")], [event(sex="M")])) == ["sex"]


def test_disqualified():
    assert codes(run([row(1)], [athlete(status="disqualified")], [event()])) == ["disqualified"]


def test_coach_required_school_warning():
    issues = run([row(1)], [athlete(has_coach=False, has_school=False)], [event()])
    assert {(i.code, i.level) for i in issues} == {("no_coach", "warning"), ("no_school", "warning")}


# --- лимиты командного зачёта ------------------------------------------


def test_team_limit_three_per_event():
    athletes = [athlete(id=i) for i in range(1, 5)]
    rows = [row(i, ath=i) for i in range(1, 5)]
    issues = run(rows, athletes, [event()])
    assert codes(issues, row_id=4) == ["team_limit"]
    assert codes(issues, row_id=3) == []
    assert "3 из 3" in issues[0].message


def test_team_limit_ignores_personal_and_vk_and_uses_event_override():
    athletes = [athlete(id=i) for i in range(1, 5)]
    rows = [row(1, ath=1), row(2, ath=2, part=L), row(3, ath=3, part=L), row(4, ath=4, part=K)]
    assert codes(run(rows, athletes, [event()])) == []
    assert codes(run(rows, athletes, [event(team_limit=1)]), row_id=4) == ["team_limit"]


def test_two_disciplines_plus_relay_per_athlete_in_team():
    events = [event(id=1), event(id=2, name="200 м"), event(id=3, name="400 м"), event(id=4, name="4x200", relay=True)]
    rows = [row(1, ev=1), row(2, ev=2), row(3, ev=4), row(4, ev=3)]
    assert codes(run(rows, [athlete()], events), row_id=4) == ["athlete_limit"]
    # лично третий вид можно
    rows[3] = row(4, ev=3, part=L)
    assert codes(run(rows, [athlete()], events)) == []


def test_second_relay_over_limit():
    events = [event(id=1, name="4x200", relay=True), event(id=2, name="4x400", relay=True)]
    issues = run([row(1, ev=1), row(2, ev=2)], [athlete()], events)
    assert codes(issues, row_id=2) == ["relay_limit"]
    assert codes(run([row(1, ev=1), row(2, ev=2)], [athlete()], events, max_team_relays=2)) == []


def test_same_athlete_twice_in_event():
    assert codes(run([row(1), row(2)], [athlete()], [event()]), row_id=2) == ["duplicate_row"]


def test_athlete_entered_by_other_organization():
    other = [row(99, org=20, organization_name="Гомельская область")]
    issues = run([row(1)], [athlete()], [event()], other_rows=other)
    assert codes(issues) == ["other_organization"]
    assert "Гомельская область" in issues[0].message


# --- документы ----------------------------------------------------------


def test_expired_license_blocks():
    a = athlete(documents=[DocInfo("license", None, date(2026, 12, 31)), *docs()[1:]])
    issues = run([row(1)], [a], [event()])
    assert codes(issues) == ["license"]
    assert "31.12.2026" in issues[0].message


def test_antidoping_level_from_settings_and_no_medical_check():
    a = athlete(documents=[DocInfo("license", None, date(2027, 12, 31))])
    issues = run([row(1)], [a], [event()])
    assert {(i.code, i.level) for i in issues} == {("antidoping", "error")}
    issues = run([row(1)], [a], [event()], antidoping_blocks=False)
    assert {(i.code, i.level) for i in issues} == {("antidoping", "warning")}


def test_foreigner_needs_foreign_antidoping_and_insurance_not_license():
    until = date(2027, 12, 31)
    a = athlete(is_foreign=True, documents=[DocInfo("rusada", None, until)])
    assert codes(run([row(1)], [a], [event()])) == ["insurance"]
    assert {i.level for i in run([row(1)], [a], [event()])} == {"warning"}  # страховку проверяет секретарь на месте
    a.documents.append(DocInfo("insurance", None, until))
    assert codes(run([row(1)], [a], [event()])) == []


# --- дедлайн и замены ---------------------------------------------------


def test_after_deadline_new_row_blocked():
    issues = run([row(1, new=True)], [athlete()], [event()], now=AFTER)
    assert codes(issues) == ["deadline"]
    assert "12.01 в 18:00" in issues[0].message


def test_after_deadline_substitution_in_same_event_allowed():
    athletes = [athlete(id=1), athlete(id=2)]
    rows = [row(2, ath=2, new=True, replaces=(1, 1, K))]
    assert codes(run(rows, athletes, [event()], now=AFTER)) == []


def test_after_deadline_substitution_into_other_event_blocked():
    events = [event(id=1), event(id=2, name="200 м")]
    rows = [row(2, ath=2, ev=2, new=True, replaces=(1, 1, K))]
    assert codes(run(rows, [athlete(id=1), athlete(id=2)], events, now=AFTER)) == ["substitution"]


def test_after_deadline_existing_rows_not_blocked():
    assert codes(run([row(1)], [athlete()], [event()], now=AFTER)) == []


# --- результат, норматив, расписание ------------------------------------


@pytest.mark.parametrize(
    "text, unit, value",
    [
        ("10.85", "time", Decimal("10.85")),
        ("1:52.30", "time", Decimal("112.30")),
        ("1.52,30", "time", Decimal("112.30")),
        ("31.03,0", "time", Decimal("1863.0")),
        ("2:10:05", "time", Decimal("7805")),
        ("7.45", "distance", Decimal("7.45")),
        ("7,45", "distance", Decimal("7.45")),
        ("6012", "points", Decimal("6012")),
    ],
)
def test_parse_result(text, unit, value):
    assert parse_result(text, unit) == value


@pytest.mark.parametrize("text, unit", [("abc", "time"), ("1:75.00", "time"), ("7.4.5", "distance"), ("-1", "distance")])
def test_parse_result_rejects(text, unit):
    with pytest.raises(ValueError):
        parse_result(text, unit)


def test_bad_or_missing_result_blocks():
    assert codes(run([row(1, result="7,2,5")], [athlete()], [event()])) == ["result_format"]
    issues = run([row(1, result="")], [athlete()], [event(mask="сс.сс", example="7.25")])
    assert codes(issues) == ["result_missing"]
    assert "сс.сс" in issues[0].message and "7.25" in issues[0].message


def test_result_out_of_range_blocks():
    from apps.competitions.services.results import result_spec

    spec = result_spec("run", "run-3000", 3000, "time")
    ev = event(name="3000 м", mask=spec.mask, example=spec.example, min_value=spec.min_value,
               max_value=spec.max_value)
    issues = run([row(1, result="67")], [athlete()], [ev])
    assert codes(issues) == ["result_range"]
    assert "м:сс.сс" in issues[0].message
    assert codes(run([row(1, result="9:45.20")], [athlete()], [ev])) == []


def test_standard_warning():
    ev = event(standard=Decimal("7.20"))
    issues = run([row(1, result="7.35")], [athlete()], [ev])
    assert [(i.code, i.level) for i in issues] == [("standard", "warning")]
    jump = event(unit="distance", name="Длина", standard=Decimal("7.00"))
    assert codes(run([row(1, result="7.10")], [athlete()], [jump])) == []


def test_schedule_overlap_warning():
    events = [event(id=1), event(id=2, name="Длина", unit="distance", start=datetime(2027, 1, 16, 10, 0))]
    assert events[0].start == events[1].start
    issues = run([row(1, ev=1, part=L), row(2, ev=2, part=L, result="6.80")], [athlete()], events)
    assert [(i.code, i.level) for i in issues] == [("schedule", "warning")]
