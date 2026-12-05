# Карбышев (№6), 05.12.2026: правки онлайна по итоговому протоколу (PDF «Карбышева 04-05.12.2026», прислал Дима).
# Бег: время и статусы (DNF вместо DNS). Техника: попытки, результат пересчитывается из попыток.
# Места считаются по правилам (portal), с протоколом в равенствах не выравниваем. Утверждение не меняем;
# у уже утверждённых видов результаты в карточках спортсменов обновляются (portal_results).
from django.db import transaction

from apps.athletes.models import Athlete
from apps.athletes.services import portal_results
from apps.competitions.models import CompetitionEvent
from apps.entries.services import open_start
from apps.lynx.services.lif import parse_time
from apps.protocols.models import HeatEntry
from apps.protocols.services import results_apply

DRY = True
CAT = {"1": "U18", "2": "U16"}


def ev(code, sex, gr):
    return CompetitionEvent.objects.get(competition_id=6, discipline__code=code, sex=sex, age_group__category=CAT[gr])


def A(text):
    ms = [("X" if m in ("x", "X") else m) for m in text.split()]
    return [{"m": m, "w": ""} for m in ms] + [{"m": "", "w": ""}] * (6 - len(ms))


TRACK = [  # вид, пол, группа, номер, время или статус
    ("run-300-sh", "M", "1", 38, "43.67"),
    ("run-300-sh", "F", "1", 559, "40.20"),
    ("run-300-sh", "F", "1", 176, "DNF"),
    ("run-300-sh", "F", "1", 455, "DNF"),
    ("run-300-sh", "F", "1", 17, "DNF"),
    ("run-300-sh", "M", "2", 630, "DNF"),
    ("run-300-sh", "F", "2", 183, "DNF"),
    ("run-300-sh", "F", "2", 285, "DNF"),
    ("run-600-sh", "M", "1", 568, "1:31.57"),
    ("run-600-sh", "F", "2", 44, "DNF"),
    ("run-1000-sh", "F", "1", 1, "2:57.90"),
    ("run-1000-sh", "F", "2", 438, "DNF"),
]
FIELD = [  # вид, пол, группа, номер, попытки (или статус)
    ("long-jump", "M", "1", 300, "X 5.91 5.69"),
    ("long-jump", "M", "1", 143, "4.76 4.88 4.95"),
    ("long-jump", "M", "1", 150, "X 4.87 4.76"),
    ("long-jump", "M", "1", 483, "6.57 6.45 X X 6.30 6.57"),
    ("long-jump", "M", "1", 484, "7.22 7.54 X 7.43 7.56 7.56"),
    ("long-jump", "F", "2", 441, "4.81 X X 5.20 X 5.20"),
    ("long-jump", "F", "2", 562, "4.30 4.45 4.61"),
    ("long-jump", "F", "2", 246, "4.75 4.51 4.42"),
    ("long-jump", "F", "2", 485, "4.85 X 4.17 4.73 4.84 4.65"),
    ("long-jump", "F", "2", 440, "5.30 5.36 5.11 5.35 5.19 5.19"),
    ("triple-jump", "M", "1", 91, "11.45 11.06 X"),
    ("triple-jump", "M", "1", 437, "13.59 13.59 13.60 X 13.39 13.60"),
    ("triple-jump", "M", "1", 484, "15.21 14.98 15.50 14.55 15.85 -"),
    ("triple-jump", "F", "1", 341, "10.81 10.83 10.67"),
    ("triple-jump", "M", "2", 193, "X r"),
    ("triple-jump", "M", "2", 290, "12.04 11.69 11.86 12.11 X 11.30"),
    ("triple-jump", "F", "2", 441, "11.36 11.67 X 11.38 9.25 11.52"),
    ("shot-put", "M", "2", 77, "14.46 X 14.55 14.99 14.99 X"),
    ("shot-put", "M", "2", 614, "14.33 14.13 14.65 14.78 14.54 -"),
    ("shot-put", "M", "2", 108, "DNS"),
    ("shot-put", "F", "2", 530, "9.51 9.58 9.97 9.50 8.87 8.37"),
    ("javelin", "M", "1", 110, "38.76 41.54 47.55 X 44.57 41.41"),
    ("javelin", "M", "1", 548, "47.27 57.86 49.39 X 53.74 X"),
    ("javelin", "M", "1", 89, "57.62 56.13 54.20 53.04 55.46 50.15"),
    ("javelin", "F", "1", 546, "34.04 33.76 34.01 33.47 X 32.38"),
    ("javelin", "M", "2", 494, "21.90 X r"),
    ("javelin", "M", "2", 498, "12.35 X r"),
    ("javelin", "F", "2", 322, "X X X 24.40 X X"),
    ("javelin", "F", "2", 148, "22.70 25.32 23.49 22.80 26.50 23.15"),
    ("discus", "F", "1", 297, "31.70 33.57 34.00 34.98 X 34.18"),
    ("discus", "F", "1", 433, "23.03 X 34.50 33.84 X X"),
    ("discus", "F", "1", 330, "21.31 X X"),
    ("discus", "F", "1", 275, "25.42 26.46 X 28.06 X 28.59"),
    ("discus", "F", "1", 542, "X 26.55 30.85 31.68 X 34.80"),
    ("discus", "F", "1", 611, "20.05 21.64 23.35 X 21.22 X"),
    ("discus", "F", "1", 436, "X 37.66 X 39.88 39.50 X"),
    ("discus", "M", "2", 610, "36.79 X 38.26 37.28 35.63 X"),
    ("discus", "F", "2", 303, "26.00 X 26.25 X 25.79 27.50"),
    ("hammer", "F", "1", 346, "X 39.39 44.86 X 47.11 X"),
    ("hammer", "F", "1", 81, "X X X 46.17 41.93 39.85"),
    ("hammer", "F", "1", 430, "52.88 54.91 X X 53.47 X"),
]

touched = {}
with transaction.atomic():
    for code, sex, gr, bib, val in TRACK:
        e = ev(code, sex, gr)
        i = HeatEntry.objects.select_related("athlete").get(heat__event=e, entry_row__bib=bib)
        old = i.status or i.result
        if val in ("DNS", "DNF", "DQ", "NM"):
            i.status, i.result_value = val, None
        else:
            i.status, i.result_value = "", parse_time(val)
        i.save(update_fields=["status", "result_value"])
        touched[e.pk] = e
        print("T", code, sex, gr, bib, i.athlete.full_name, old, "->", val)
    for code, sex, gr, bib, val in FIELD:
        e = ev(code, sex, gr)
        i = HeatEntry.objects.select_related("athlete").get(heat__event=e, entry_row__bib=bib)
        old = (i.status, i.result, [a.get("m") for a in i.attempts] if isinstance(i.attempts, list) else i.attempts)
        if val == "DNS":
            i.status, i.attempts = "DNS", []
        else:
            i.attempts = A(val)
            i.status = "NM" if val == "X r" or all(m in ("X", "r", "-") for m in val.split()) and "r" in val else ""
        i.save(update_fields=["status", "attempts"])
        touched[e.pk] = e
        print("F", code, sex, gr, bib, i.athlete.full_name, old, "->", val)
    # Высота юноши 2 гр.: Каратченя №40 в протоколе ххх на 1.45 (NM), на сайте его в виде не было
    e = ev("high-jump", "M", "2")
    if not HeatEntry.objects.filter(heat__event=e, athlete__last_name="Каратченя").exists():
        rows = HeatEntry.objects.filter(entry_row__entry__competition_id=6, entry_row__bib=40).select_related("athlete", "entry_row")
        a = rows.first().athlete
        team = rows.first().entry_row.team
        rnd = e.heats.values_list("round", flat=True).first()
        row = open_start.add_participant(e, a, team=team, bib=40, heat=1,
                                         lane=HeatEntry.objects.filter(heat__event=e).count() + 1, round_no=rnd)
        i = HeatEntry.objects.get(heat__event=e, entry_row=row)
        i.attempts = {"1.45": "XXX"}
        i.save(update_fields=["attempts"])
        touched[e.pk] = e
        print("ADD", a.pk, a.full_name, team)
    for e in touched.values():
        results_apply.recompute_event(e)
        if e.results_official_at:
            portal_results.sync_event_safely(e)
        print("EV", e.pk, e.discipline.code, e.sex, e.age_group.category, "утверждён" if e.results_official_at else "")
    keys = {(code, sex, gr, bib) for code, sex, gr, bib, _ in TRACK + FIELD}
    for code, sex, gr, bib in sorted(keys):
        i = HeatEntry.objects.select_related("athlete").get(heat__event=ev(code, sex, gr), entry_row__bib=bib)
        print("R", code, sex, gr, bib, i.athlete.full_name, i.status, i.result, i.place, i.rank)
    for i in HeatEntry.objects.filter(heat__event=ev("high-jump", "M", "2")).select_related("athlete").order_by("place"):
        print("HJ", i.place, i.athlete.full_name, i.status, i.result)
    if DRY:
        transaction.set_rollback(True)
        print("ПРОБНЫЙ ПРОГОН")
