# «Рождественские старты» (№27): окончательные стартовые по xlsm секретаря «АХ_Зима_etalon» (Дима 20.12.2026).
# Тот же порядок, что xmas_start_lists.py (19.12, по PDF): правки забегов/дорожек, кого нет — убираем.
# Забеги, дорожки (порядок в секторах), нагрудные номера и участие (л, в/к) как у секретаря.
# Спортсмен: сначала уже внесённый в соревнование (ФИО и пол), иначе из базы (ФИО, пол, дата), иначе участник без
# карточки. Кого нет в стартовых секретаря, убираем из вида (результатов ещё нет). Повторный запуск ничего не дублирует.
import base64, gzip, json
from collections import defaultdict
from datetime import date

from django.db import transaction

from apps.competitions.models import Competition, CompetitionEvent
from apps.entries.models import EntryRow
from apps.entries.services import open_start
from apps.protocols.models import HeatEntry

DRY = True
PK = 27
RECS = json.loads(gzip.decompress(base64.b64decode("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")))
NO_BIB = {("Сергеев", "Тимур")}        # Дима 20.12: номер не давать, уточнит        # у секретаря № 145 и у Северова Тимура, и у Сергеева Тимура


def norm(s):
    return " ".join((s or "").replace("ё", "е").replace("Ё", "Е").lower().split())


def team_of(rest):
    t = rest.split()
    if not t:
        return ""
    return " ".join(t[:2]) if t[0] == "г." else t[0]


c = Competition.objects.get(pk=PK)
events = {(e.discipline.code, e.sex): e for e in c.events.select_related("discipline")}
rows = list(EntryRow.objects.filter(entry__competition=c).select_related("athlete", "event__discipline"))
print("было строк:", len(rows), "| мест в забегах:", HeatEntry.objects.filter(heat__event__competition=c).count())
known = {}
for r in rows:
    known.setdefault((norm(r.athlete.last_name), norm(r.athlete.first_name), r.athlete.sex), r.athlete)

with transaction.atomic():
    want = defaultdict(set)
    report = defaultdict(list)
    for x in RECS:
        ev = events[(x["ev"], x["sex"])]
        d, m, y = map(int, x["dob"].split("."))
        a = known.get((norm(x["last"]), norm(x["first"]), x["sex"]))
        how = "внесён"
        if a is None:
            team = team_of(x["rest"])
            a, from_db = open_start.get_athlete(x["last"], x["first"], x["sex"], birth_date=date(y, m, d), team=team)
            how = "база" if from_db else "без карточки"
            known[(norm(x["last"]), norm(x["first"]), x["sex"])] = a
            report[how].append(f"#{a.pk} {a.last_name} {a.first_name} {a.birth_date} | {x['rest']} | {x['ev']} {x['sex']}")
        if str(a.birth_date) != f"{y:04d}-{m:02d}-{d:02d}" and how != "без карточки":
            report["дата у секретаря не как в карточке"].append(f"#{a.pk} {a.last_name} {a.first_name}: {x['dob']} / {a.birth_date}")
        bib = None if (x["last"], x["first"]) in NO_BIB else x["bib"]
        team = team_of(x["rest"]) if a.is_guest else ""
        try:
            row = open_start.add_participant(ev, a, team=team, bib=bib, heat=x["heat"], lane=x["pos"])
        except open_start.ParticipantError as exc:
            report["ошибки"].append(f"{x['last']} {x['first']} {x['ev']}: {exc}")
            continue
        if row.participation != x["part"]:
            row.participation = x["part"]
            row.save(update_fields=["participation"])
        want[ev.pk].add(row.pk)
    for r in EntryRow.objects.filter(entry__competition=c).select_related("athlete", "event__discipline"):
        if r.pk not in want[r.event_id]:
            report["убран (нет в стартовых)"].append(f"#{r.athlete_id} {r.athlete.last_name} {r.athlete.first_name} | {r.event.discipline.code} {r.event.sex}")
            open_start.remove_participant(r)
    for ev in c.events.all():
        open_start.normalize_rounds(ev)
    for k, v in report.items():
        print(f"== {k}: {len(v)}")
        for s in v:
            print("   ", s)
    for ev in c.events.select_related("discipline").order_by("start_at"):
        hs = ev.heats.order_by("round", "number")
        print("  ", ev.discipline.code, ev.sex, "| строк", ev.entry_rows.count(), "| забеги",
              [(h.round, h.number, h.entries.count()) for h in hs])
    c.refresh_from_db()
    print("итого строк:", EntryRow.objects.filter(entry__competition=c).count(), "| стартовые опубликованы:",
          c.start_published_at)
    if DRY:
        transaction.set_rollback(True)
        print("ПРОБНЫЙ ПРОГОН: ничего не записано")
