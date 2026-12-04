# Турнир Карбышева (№6), 2 группа (U16, 2012-2013 г.р.): стартовые протоколы на 05.12.2026 из файла секретаря
# «Старт день 2 КАРБЫШЕВА.xlsm». Забеги, дорожки (порядок в технике) и номера как в файле.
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
SKIP_BIBS = {186}   # Анисковец Александр: №186 уже у Анисковец Ангелины (1 гр.), ждём Диму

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
    # Литвинчук Иван №199: 04.12 заведён без карточки с 25.06.2013 (опечатка года в файле), в базе он id 23558 (2012).
    from apps.entries.models import EntryRow
    real = Athlete.objects.get(pk=23558)
    assert real.last_name == "Литвинчук" and real.first_name == "Иван", real
    for row in EntryRow.objects.filter(entry__competition_id=6, bib=199).select_related("athlete"):
        if row.athlete.status == Athlete.Status.GUEST and row.athlete.last_name == "Литвинчук":
            print("ЛИТВИНЧУК: строка", row.pk, "гость", row.athlete_id, "→", real.pk)
            HeatEntry.objects.filter(entry_row=row).update(athlete=real)
            row.athlete = real
            row.save(update_fields=["athlete"])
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
