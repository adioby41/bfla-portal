# Турнир Карбышева (№6), 1 группа (U18, 2010-2011 г.р.): стартовые протоколы на 04.12.2026 из файла секретаря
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

CODES = {"60": ("run-60-sh", "run-60"), "600": ("run-600-sh", "run-600"), "walk5000": ("walk-5000-sh", "walk-5000"),
         "long": ("long-jump",), "high": ("high-jump",), "jav": ("javelin",), "disc": ("discus",)}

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
