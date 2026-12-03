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
