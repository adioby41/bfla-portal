"""Шорт-трек (Дима 09.12.2026): всё, что в зале бежится по кругу, — вид «шорт-трек»; 60 м остаются «60 м».
В залах: бег от 150 м, ходьба, с/п, эстафеты -> вариант «-sh» (недостающие виды создаются).
Залы с 100 м в апреле–октябре становятся стадионом; зимние залы со 100 м не трогаются — печатаются для проверки (вероятно, это стадион).
На стадионах: «-sh» -> уличный вид. DRY = True: только печать."""
DRY = True
from collections import Counter

from django.db import transaction

from apps.athletes.models import ArchiveCompetition, ProtocolResult
from apps.athletes.services import protocol_results as pr
from apps.competitions.models import Discipline

ROAD = {"walk-2km": "walk-2000", "walk-3km": "walk-3000", "walk-5km": "walk-5000", "walk-10km": "walk-10000"}
TRACK = ("run", "walk", "steeple", "relay")
NEW = {"run-150": "150шт", "walk-1000": "1000шт_сх", "walk-2000": "2000шт_сх", "steeple-1500": "1500сп шт"}

with transaction.atomic():
    disc = {d.code: d for d in Discipline.objects.all()}
    for base, short in NEW.items():
        b = disc[base]
        name = b.name.replace("Ходьба ", "Ходьба ") + " шорт-трек"
        d, created = Discipline.objects.get_or_create(code=base + "-sh", defaults=dict(
            name=name, short_name=short, group=b.group, unit=b.unit, distance_m=b.distance_m, short_track=True,
            sort_order=b.sort_order + 1))
        disc[d.code] = d
        print("вид", d.code, d.name, "создан" if created else "был")

    def target(code, indoor):
        if indoor:
            if code.endswith("-sh"):
                return None
            base = ROAD.get(code, code)
            d = disc.get(base)
            if not d or d.group not in TRACK or (d.distance_m or 0) <= 100 or base in ("run-60",):
                return None
            return base + "-sh" if base + "-sh" in disc else None
        return code.removesuffix("-sh") if code.endswith("-sh") and code.removesuffix("-sh") in disc else None

    ids, moved, dup, skipped, miss = set(), Counter(), 0, [], Counter()
    for c in ArchiveCompetition.objects.all():
        rows = list(ProtocolResult.objects.filter(archive_competition=c).select_related("discipline"))
        if c.indoor and any(r.discipline.code in ("run-100", "hurdles-100", "hurdles-110") for r in rows) \
                and 4 <= c.start_date.month <= 10:
            c.indoor = False; c.edited = True; c.save(update_fields=["indoor", "edited"])
            print("ЗАЛ->СТАДИОН\t#%d\t%s\t%s" % (c.pk, c.start_date, c.name[:90]))
        if c.indoor and any(r.discipline.code in ("run-100", "hurdles-100", "hurdles-110") for r in rows):
            n = sum(1 for r in rows if target(r.discipline.code, True))
            if n:
                skipped.append((c, n))
            continue
        for r in rows:
            code = r.discipline.code
            new = target(code, c.indoor)
            if c.indoor and not new and not code.endswith("-sh") and disc[code].group in TRACK and (disc[code].distance_m or 0) > 100:
                miss[code] += 1
            if not new:
                continue
            if ProtocolResult.objects.filter(athlete_id=r.athlete_id, discipline=disc[new], date=r.date, result=r.result,
                                             round=r.round).exists():
                r.delete(); dup += 1
            else:
                r.discipline = disc[new]; r.save(update_fields=["discipline"])
            moved[(code, new)] += 1
            ids.add(r.athlete_id)
    for (a, b), v in moved.most_common():
        print("ПЕРЕНОС\t%s -> %s\t%d" % (a, b, v))
    print("всего перенесено", sum(moved.values()), "из них дублей убрано", dup)
    for code, v in miss.most_common():
        print("НЕТ ШТ-ВИДА\t%s\t%d" % (code, v))
    for c, n in skipped:
        print("ЗАЛ СО 100м\t#%d\t%s\t%d строк по кругу\t%s" % (c.pk, c.start_date, n, c.name[:90]))
    print("ЛР/СБ:", dict(pr.rebuild_bests(ids)))
    if DRY:
        transaction.set_rollback(True)
        print("DRY: ничего не записано")
    else:
        print("ЗАПИСАНО")
