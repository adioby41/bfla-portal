# Турнир Карбышева (№6), 1 группа (U18, 2010-2011 г.р.): стартовые протоколы на 05.12.2026 из файла секретаря
# «1 гр. Карбышева 04-05.12.2026.xlsm». Забеги, дорожки (порядок в технике) и номера как в файле.
# Спортсмен из базы ищется по фамилии, имени, полу и точной дате рождения, затем по году (open_start.get_athlete);
# кого нет в базе, заводим участником без карточки (как обычная загрузка без заявок).
import base64
import gzip
import json
from collections import Counter, defaultdict
from datetime import datetime

from django.db import transaction

from apps.athletes.models import Athlete
from apps.competitions.models import Competition
from apps.entries.services import open_start
from apps.protocols.models import HeatEntry

DRY = True
SKIP_BIBS = {636}   # Кравчук Арсений: в файле №636, на сайте 636 у Якутенко Марии; ждём ответа Димы

DATA = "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"
rows = json.loads(gzip.decompress(base64.b64decode(DATA)))

CODES = {"h60": ("hurdles-60",), "300": ("run-300-sh",), "1000": ("run-1000-sh",), "2000": ("run-2000-sh",),
         "walk3000": ("walk-3000-sh",), "triple": ("triple-jump",), "shot": ("shot-put",), "hammer": ("hammer",)}

comp = Competition.objects.get(pk=6)
print("COMP", comp.pk, comp.name, comp.entries_mode, "start_published", comp.start_published_at)
events = list(comp.events.select_related("discipline", "age_group"))
for e in sorted(events, key=lambda e: (e.age_group.category, e.sex, e.discipline.code)):
    n = HeatEntry.objects.filter(heat__event=e).count()
    print("EV", e.pk, e.age_group.category, e.sex, e.discipline.code, e.start_at, "multi" if e.multi_round else "",
          "heats", e.heats.count(), "entries", n)


def event_for(key, sex):
    found = [e for e in events if e.age_group.category == "U18" and e.sex == sex
             and any(e.discipline.code == c or e.discipline.code.startswith(c + "-") for c in CODES[key])]
    exact = [e for e in found if e.discipline.code in CODES[key]]
    found = exact or found
    return found[0] if len(found) == 1 else None, found


def find_exact(last, first, sex, birth):
    q = (Athlete.objects.exclude(status__in=[Athlete.Status.GUEST, Athlete.Status.ARCHIVED])
         .filter(last_name__iexact=last, sex=sex, birth_date=birth))
    c = [a for a in q if open_start._norm(a.first_name) == open_start._norm(first)]
    return c


stats = Counter()
problems = []
guests_new, guests_old, by_year = [], [], []
with transaction.atomic():
    touched = set()
    for r in rows:
        if r["bib"] in SKIP_BIBS:
            problems.append(f"ПРОПУЩЕН {r['sheet']} №{r['bib']} {r['name']}")
            continue
        event, cand = event_for(r["ev"], r["sex"])
        if event is None:
            problems.append(f"ВИД не найден/неоднозначен {r['sheet']}: {[c.discipline.code for c in cand]}")
            continue
        last, first = open_start.split_name(r["name"])
        birth = datetime.strptime(r["birth"], "%d.%m.%Y").date()
        exact = find_exact(last, first, r["sex"], birth)
        if len(exact) == 1:
            athlete = exact[0]
            stats["база, точная дата"] += 1
        else:
            if len(exact) > 1:
                problems.append(f"ДВОЙНИКИ в базе {r['name']} {r['birth']}: {[a.pk for a in exact]}")
            before = Athlete.objects.count()
            athlete, from_db = open_start.get_athlete(last, first, r["sex"], birth.year, birth)
            if from_db:
                stats["база, по году"] += 1
                by_year.append(f"{r['name']} {r['birth']} → id {athlete.pk} д.р. {athlete.birth_date:%d.%m.%Y}")
            elif Athlete.objects.count() > before:
                stats["новый без карточки"] += 1
                guests_new.append(f"{r['name']} {r['birth']} {r['team']}")
            else:
                stats["уже был без карточки"] += 1
                guests_old.append(f"{r['name']} {r['birth']}")
        try:
            open_start.add_participant(event, athlete, team=r["team"], bib=r["bib"], heat=r["heat"], lane=r["lane"],
                                       round_no=open_start.default_round(event))
            stats["добавлено"] += 1
            touched.add(event.pk)
        except open_start.ParticipantError as exc:
            problems.append(f"{r['sheet']} №{r['bib']} {r['name']}: {exc}")
    for e in comp.events.filter(pk__in=touched):
        open_start.normalize_rounds(e)

    print("\nИТОГ", dict(stats))
    print("\nПРОБЛЕМЫ", len(problems))
    for p in problems:
        print(" ", p)
    print("\nПО ГОДУ (дата в базе другая):")
    for p in by_year:
        print(" ", p)
    print("\nНОВЫЕ БЕЗ КАРТОЧКИ", len(guests_new))
    for p in guests_new:
        print(" ", p)
    print("\nУЖЕ БЫЛИ БЕЗ КАРТОЧКИ", len(guests_old))
    for p in guests_old:
        print(" ", p)
    print("\nСТАРТ ПОСЛЕ ЗАГРУЗКИ")
    for e in comp.events.filter(pk__in=touched).select_related("discipline"):
        for h in e.heats.all():
            items = list(h.entries.select_related("athlete", "entry_row").order_by("position"))
            print(f"{e.discipline.code} {e.sex} круг {h.round} {h.label or 'поток'} {h.start_at}: "
                  + "; ".join(f"{i.position} №{i.entry_row.bib} {i.athlete.last_name}" for i in items))
    if DRY:
        transaction.set_rollback(True)
        print("\nПРОБНЫЙ ПРОГОН: ничего не записано")
