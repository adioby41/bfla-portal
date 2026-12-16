# «Рождественские старты» (№27): участники по заявке (CSV от Димы 16.12.2026).
# Спортсмены сопоставлены с карточками заранее (сверка xmas_entries_check.py), здесь pk карточек.
# Латиница пишется только в карточки, где её нет. Даты, принадлежность, тренеры в карточках не меняются.
# Новые белорусы без карточки: карточка (как для заявки), иностранка: участник без карточки.
# Гайдель → #66, Денисевич → #27226 (по видам и результатам); строка «Перов Арсений / KRUPSKAYA DARYA» ждёт Диму. Повторный запуск ничего не дублирует.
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
