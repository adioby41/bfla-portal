# «Рождественские старты» (№27): участники по заявке (CSV от Димы 16.12.2026).
# Спортсмены сопоставлены с карточками заранее (сверка xmas_entries_check.py), здесь pk карточек.
# Латиница пишется только в карточки, где её нет. Даты, принадлежность, тренеры в карточках не меняются.
# Новые белорусы без карточки: карточка (как для заявки), иностранка: участник без карточки.
# Спорные (Перов/Крупская, Денисевич, Гайдель) не вносятся до решения Димы. Повторный запуск ничего не дублирует.
import base64, gzip, json
from datetime import date

from django.db import transaction
from django.utils import timezone

from apps.accounts.models import Region
from apps.athletes.models import Athlete, Coach, SportsSchool
from apps.athletes.services.coach_tools import find_matching
from apps.athletes.services.coaches import split_coaches
from apps.competitions.models import Competition, CompetitionEvent
from apps.entries.models import EntryRow
from apps.entries.services import open_start

DRY = True
PK = 27
PLAN = json.loads(gzip.decompress(base64.b64decode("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")))


def dmy(s):
    d, m, y = s.split(".")
    return date(int(y), int(m), int(d))


c = Competition.objects.get(pk=PK)
assert c.entries_mode == Competition.EntriesMode.OPEN, c.entries_mode
events = {(e.discipline.code, e.sex): e for e in c.events.select_related("discipline")}
print("было строк участников:", EntryRow.objects.filter(entry__competition=c).count())

# проверка: каждый pk — тот, кого ждём
bad = []
for pk, (last, bd) in PLAN["expect"].items():
    a = Athlete.objects.filter(pk=int(pk)).first()
    if a is None or a.last_name.replace("ё", "е") != last.replace("ё", "е") or str(a.birth_date) != bd:
        bad.append((pk, last, bd, a and (a.last_name, str(a.birth_date))))
assert not bad, bad

# для решения Димы: результаты спорных карточек по годам
from apps.athletes.models import ProtocolResult
for pk in (66, 27226, 40757, 15409, 18030):
    a = Athlete.objects.get(pk=pk)
    rs = ProtocolResult.objects.filter(athlete=a).order_by("-date")[:6]
    print(f"СПОРНЫЙ #{pk} {a.last_name} {a.first_name} {a.birth_date} {a.region} | {a.coaches_text} |",
          "; ".join(f"{r.date} {r.discipline.code} {r.result} {r.competition[:40]}" for r in rs))

with transaction.atomic():
    made = {}
    minsk = Region.objects.get(name="г.Минск")
    for key, d in PLAN["new"].items():
        a = Athlete.objects.exclude(status=Athlete.Status.GUEST).filter(
            last_name=d["last"], first_name=d["first"], birth_date=dmy(d["dob"])).first()
        if a is None:
            school = SportsSchool.objects.filter(name__icontains=d["school"]).first() if d["school"] else None
            a = Athlete.objects.create(last_name=d["last"], first_name=d["first"], sex=d["sex"],
                                       birth_date=dmy(d["dob"]), region=minsk, school=school,
                                       last_name_lat=d["llat"], first_name_lat=d["flat"],
                                       coaches_text=d["coaches"][:255])
            linked = []
            for cl, cf, cm in split_coaches(d["coaches"]):
                coach = find_matching(cl, cf, cm) if cf else None
                if coach is not None:
                    a.coaches.add(coach)
                    a.current_coaches.add(coach)
                    linked.append(str(coach))
            print(f"НОВАЯ КАРТОЧКА #{a.pk} {a.last_name} {a.first_name} {a.birth_date} | {a.last_name_lat} {a.first_name_lat}"
                  f" | {school or '-'} | тренеры: {', '.join(linked) or '-'}")
        made[key] = a
    for key, d in PLAN["guests"].items():
        a, from_db = open_start.get_athlete(d["last"], d["first"], d["sex"], birth_date=dmy(d["dob"]), team=d["team"])
        print("БЕЗ КАРТОЧКИ" if not from_db else "НАЙДЕН", a.pk, a.last_name, a.first_name, a.birth_date)
        made[key] = a

    n_lat = 0
    for pk, (llat, flat) in PLAN["latin"].items():
        a = Athlete.objects.get(pk=int(pk))
        if a.last_name_lat or a.first_name_lat:
            continue
        a.last_name_lat, a.first_name_lat = llat, flat
        a.save(update_fields=["last_name_lat", "first_name_lat"])
        n_lat += 1
        print(f"ЛАТИНИЦА #{a.pk} {a.last_name} {a.first_name} → {llat} {flat}")

    added, problems, touched = 0, [], set()
    for line, who, code in PLAN["entries"]:
        if isinstance(who, str):
            a = made[who[4:]]
            team = PLAN["guests"].get(who[4:], {}).get("team", "")
        else:
            a, team = Athlete.objects.get(pk=who), ""
        ev = events.get((code, a.sex))
        if ev is None:
            problems.append(f"строка {line}: нет вида {code} {a.sex}")
            continue
        try:
            open_start.add_participant(ev, a, team=team)
        except open_start.ParticipantError as exc:
            problems.append(f"строка {line}: {exc}")
            continue
        touched.add(ev.pk)
        added += 1
    for ev in CompetitionEvent.objects.filter(pk__in=touched):
        open_start.normalize_rounds(ev)
    print("ДОБАВЛЕНО строк:", added, "| латиница дописана:", n_lat, "| новых карточек:", len(PLAN["new"]),
          "| без карточки:", len(PLAN["guests"]))
    print("ПРОБЛЕМЫ:", problems or "нет")
    print("НЕ ВНЕСЕНЫ (ждут решения):", PLAN["hold"])
    for ev in c.events.select_related("discipline").order_by("start_at"):
        print("  ", timezone.localtime(ev.start_at).strftime("%H:%M"), ev.discipline.code, ev.sex, "участников:",
              ev.entry_rows.count())
    print("всего строк:", EntryRow.objects.filter(entry__competition=c).count())
    if DRY:
        transaction.set_rollback(True)
        print("ПРОБНЫЙ ПРОГОН: ничего не записано")
