# «Рождественские старты» (№27): тренеры из заявки, которых нет в карточке, добавляются (Дима 16.12.2026:
# старых не убирать, новых добавлять как действующих). Нет в справочнике: заводим, если есть инициалы и нет
# похожего (опечатка) у спортсмена. Только фамилия: берём, если такой тренер в справочнике один.
import base64, gzip, json
from difflib import SequenceMatcher

from django.db import transaction

from apps.athletes.models import Athlete, Coach
from apps.athletes.services.coach_tools import find_matching
from apps.athletes.services.coaches import split_coaches

DRY = True
MAP = json.loads(gzip.decompress(base64.b64decode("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")))


def n(s):
    return (s or "").replace("ё", "е").lower()


added = created = 0
skipped = []
with transaction.atomic():
    for pk, text in MAP.items():
        a = Athlete.objects.get(pk=int(pk))
        have = list(a.coaches.all())
        new = []
        text = text.replace("Бовтреля", "Бовтрель").replace("Киричёнок", "Кириченок")   # опечатки заявки
        for cl, cf, cm in split_coaches(text):
            if any(n(h.last_name) == n(cl) for h in have):
                continue
            if any(SequenceMatcher(None, n(h.last_name), n(cl)).ratio() >= 0.8 and n(h.first_name[:1]) == n(cf[:1])
                   for h in have):
                skipped.append(f"#{a.pk} {a.last_name}: {cl} {cf}{cm} похож на уже имеющегося")
                continue
            coach = find_matching(cl, cf, cm) if cf else None
            if coach is None and not cf:
                same = list(Coach.objects.filter(last_name=cl)[:2])
                coach = same[0] if len(same) == 1 else None
                if coach is None:
                    skipped.append(f"#{a.pk} {a.last_name}: «{cl}» без инициалов, в справочнике {'нет' if not same else 'несколько'}")
                    continue
            if coach is None:
                coach = Coach.objects.create(last_name=cl, first_name=cf, middle_name=cm)
                created += 1
                print("  новый тренер в справочнике:", coach)
            a.coaches.add(coach)
            a.current_coaches.add(coach)
            have.append(coach)
            new.append(str(coach))
            added += 1
        if new:
            if a.coaches_text:
                a.coaches_text = (a.coaches_text + ", " + ", ".join(new))[:255]
            else:
                a.coaches_text = ", ".join(new)[:255]
            a.save(update_fields=["coaches_text"])
            print(f"#{a.pk} {a.last_name} {a.first_name}: + {', '.join(new)}")
    print("ДОБАВЛЕНО связей:", added, "| новых тренеров:", created)
    print("ПРОПУЩЕНО:", *skipped, sep="\n  ")
    if DRY:
        transaction.set_rollback(True)
        print("ПРОБНЫЙ ПРОГОН: ничего не записано")
