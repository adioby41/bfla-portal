"""Зал/стадион у соревнований (09.12.2026, вопрос Димы). DRY = True: только печать.
1) Летние старты, записанные как зал (ЧРБ июнь 2024, первенства Минска и Могилёвской обл. июнь 2020):
   отметка «стадион», виды «-sh» -> уличные.
2) Зимние (ноябрь–март) старты с 60 м и без 100 м, записанные как стадион: отметка «зал»,
   виды, у которых есть вариант «-sh», переводятся в него (200, 400, 800… м в манеже)."""
DRY = True
from django.db import transaction

from apps.athletes.models import ArchiveCompetition, ProtocolResult
from apps.athletes.services import protocol_results as pr
from apps.competitions.models import Discipline

SUMMER = [2342, 1972, 1969]
disc = {d.code: d for d in Discipline.objects.all()}


def recode(comp, to_sh):
    moved = dup = 0
    for r in ProtocolResult.objects.filter(archive_competition=comp).select_related("discipline"):
        code = r.discipline.code
        new = (code + "-sh") if to_sh and not code.endswith("-sh") else (code.removesuffix("-sh") if not to_sh else None)
        if not new or new == code or new not in disc:
            continue
        if ProtocolResult.objects.filter(athlete_id=r.athlete_id, discipline=disc[new], date=r.date, result=r.result,
                                         round=r.round).exists():
            r.delete(); dup += 1
        else:
            r.discipline = disc[new]; r.save(update_fields=["discipline"]); moved += 1
    return moved, dup


with transaction.atomic():
    ids = set()
    for c in ArchiveCompetition.objects.filter(pk__in=SUMMER):
        m, d = recode(c, False)
        print("ЛЕТО\t#%d\t%s\t%s\tвидов перенесено %d, дублей убрано %d\t%s" % (c.pk, c.start_date, "зал->стадион", m, d, c.name[:80]))
        c.indoor = False; c.edited = True; c.save(update_fields=["indoor", "edited"])
        ids |= set(ProtocolResult.objects.filter(archive_competition=c).values_list("athlete_id", flat=True))
    for c in ArchiveCompetition.objects.filter(indoor=False, start_date__month__in=[11, 12, 1, 2, 3]):
        codes = set(ProtocolResult.objects.filter(archive_competition=c).values_list("discipline__code", flat=True))
        if not codes & {"run-60", "hurdles-60"} or codes & {"run-100", "hurdles-100", "hurdles-110"}:
            continue
        m, d = recode(c, True)
        print("ЗИМА\t#%d\t%s\tстадион->зал\tвидов в манеж %d, дублей убрано %d\t%s" % (c.pk, c.start_date, m, d, c.name[:80]))
        c.indoor = True; c.edited = True; c.save(update_fields=["indoor", "edited"])
        ids |= set(ProtocolResult.objects.filter(archive_competition=c).values_list("athlete_id", flat=True))
    dna = ProtocolResult.objects.filter(source="2023__февраль__ДЛА_2023.pdf")
    ids |= set(dna.values_list("athlete_id", flat=True))
    print("DNA 2023 (Дима: DNA не нужны) удалено:", dna.delete()[0])
    print("ЛР/СБ:", dict(pr.rebuild_bests(ids)))
    if DRY:
        transaction.set_rollback(True)
        print("DRY: ничего не записано")
    else:
        print("ЗАПИСАНО")
