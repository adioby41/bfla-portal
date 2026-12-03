# Турнир Карбышева (№6), 2 группа (U16, 2012-2013 г.р.): стартовые протоколы на 04.12.2026 из файла секретаря
# «2 гр. Карбышева 04-05.12.2026.xlsm». Забеги, дорожки (порядок в технике) и номера как в файле.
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
SKIP_BIBS = set()   # Рудько Александра №367: 600 м девушки, забег 4, дорожка 1 (Дима)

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
    found = [e for e in events if e.age_group.category == "U16" and e.sex == sex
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
