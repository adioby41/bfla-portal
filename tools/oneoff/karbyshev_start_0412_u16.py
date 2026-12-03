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
SKIP_BIBS = {367}   # Рудько Александра (девушка) стоит в 600 м юноши: ждём ответа Димы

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
