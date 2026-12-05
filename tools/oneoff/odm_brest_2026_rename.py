# ОДМ Брестской области 10-11.06.2026 (архив 1369) загружены под общим именем «Олимпийские дни молодежи»,
# из-за чего в профилях они выглядят как республиканские ОДМ. Даём имя как в 2025 году.
from django.db import transaction

from apps.athletes.models import ArchiveCompetition, ProtocolResult

DRY = True

NAME = "Олимпийские дни молодежи Брестской области по легкой атлетике среди юношей и девушек 2009-2010 г.р."
SRC = "2026__июнь__ОДМ Брестской области.pdf"

with transaction.atomic():
    ac = ArchiveCompetition.objects.get(pk=1369)
    assert ac.sources.strip() == SRC, ac.sources
    print("ARCH", ac.pk, repr(ac.name), "->", repr(NAME), ac.start_date, ac.end_date, "level", ac.level, "city", ac.city)
    ac.name = NAME
    ac.level = ArchiveCompetition.Level.REGIONAL
    ac.edited = True  # автоматическая разметка не вернёт «Республиканский»
    ac.save(update_fields=["name", "level", "edited"])
    qs = ProtocolResult.objects.filter(source=SRC)
    print("ROWS", qs.count(), "other comp names", list(qs.exclude(competition="Олимпийские дни молодежи").values_list("competition", flat=True).distinct()))
    print("UPDATED", qs.update(competition=NAME))
    if DRY:
        transaction.set_rollback(True)
        print("DRY: откат")
