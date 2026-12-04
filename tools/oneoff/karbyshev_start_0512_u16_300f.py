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
