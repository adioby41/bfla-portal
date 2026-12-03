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
