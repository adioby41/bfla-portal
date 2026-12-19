# «Рождественские старты» (№27): стартовые по PDF секретаря «АХ_Зима_etalon» (Дима 19.12.2026).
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
NO_BIB = {("Сергеев", "Тимур")}        # у секретаря № 145 и у Северова Тимура, и у Сергеева Тимура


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
