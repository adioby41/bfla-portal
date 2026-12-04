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
SKIP_BIBS = set()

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
