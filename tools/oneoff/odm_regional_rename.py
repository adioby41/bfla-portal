# Областные ОДМ в архиве загружены под общим именем «Олимпийские дни молодежи» с уровнем «Республиканский»
# (как Брест 2026, архив 1369). Даём имя с областью и годами рождения, уровень «Областной» (г.Минск — «Городской»).
# 1364 (2018) и 1965 (2020): 301 из 303 и 252 из 286 спортсменов из одной области — тоже областные.
from collections import Counter

from django.db import transaction

from apps.athletes.models import ArchiveCompetition, ProtocolResult

DRY = True
R = ArchiveCompetition.Level.REGIONAL
FIX = {
    1364: ("Олимпийские дни молодежи Могилевской области (юноши, девушки {y})", R),
    1965: ("Олимпийские дни молодёжи Витебской области (юноши, девушки {y})", R),
    1365: ("Олимпийские дни молодежи Брестской области (юноши, девушки {y})", R),
    1366: ("Олимпийские дни молодежи Гомельской области (юноши, девушки {y})", R),
    1786: ("Олимпийские дни молодёжи Витебской области (юноши, девушки {y})", R),
    1367: ("Олимпийские дни молодежи Брестской области (юноши, девушки {y})", R),
    1368: ("Олимпийские дни молодежи Брестской области (юноши, девушки {y})", R),
    1371: (None, ArchiveCompetition.Level.CITY),
}
LOOK = []


def info(ac):
    qs = ProtocolResult.objects.filter(archive_competition=ac)
    years = Counter(qs.values_list("athlete__birth_date__year", flat=True))
    regions = Counter(qs.values_list("athlete__region__name", flat=True))
    comps = Counter(qs.values_list("competition", flat=True))
    return qs, years, regions, comps


with transaction.atomic():
    for pk in LOOK + list(FIX):
        ac = ArchiveCompetition.objects.get(pk=pk)
        qs, years, regions, comps = info(ac)
        top = [y for y, _ in years.most_common(2)]
        print("AC", pk, repr(ac.name), ac.start_date, ac.level, ac.city, "|", ac.sources.replace("\n", " ; "))
        print("   years", years.most_common(5), "regions", regions.most_common(6), "comps", dict(comps))
        if pk not in FIX:
            continue
        tmpl, level = FIX[pk]
        fields = ["level", "edited"]
        if tmpl:
            y1, y2 = sorted(top)
            ac.name = tmpl.format(y=f"{y1}-{y2} гг.р.")
            fields.append("name")
            print("   UPD rows", qs.update(competition=ac.name))
        ac.level, ac.edited = level, True
        ac.save(update_fields=fields)
        print("   NEW", repr(ac.name), ac.level)
    if DRY:
        transaction.set_rollback(True)
        print("DRY: откат")
