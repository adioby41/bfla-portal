# Турнир Карбышева (№6), 2 группа (U16, 2012-2013 г.р.): стартовые протоколы на 05.12.2026 из файла секретаря
# скриншота 300 м девушек (забеги 1-12, Дима 04.12). Забеги, дорожки (порядок в технике) и номера как в файле.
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
