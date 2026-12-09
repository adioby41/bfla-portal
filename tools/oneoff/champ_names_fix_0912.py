"""Названия ЧРБ после перезагрузки архива (09.12.2026): лето 2024 было записано как зал,
2010/2018 зал и лето 2015 лежали под именами файлов. DRY = True: только печать."""
DRY = True
from django.db import transaction

from apps.athletes.models import ArchiveCompetition, ProtocolResult

IN, OUT = "Чемпионат Республики Беларусь в помещении", "Чемпионат Республики Беларусь"
FIX = {
    "2010__год__Belarussion indoor championship 2010 .pdf": (IN, True),
    "2015__июль__rb_2015-grodno.pdf": (OUT, False),
    "2018__февраль__ЧРБ в помещении 15-17.02 Могилев.pdf": (IN, True),
    "2024__июнь__BLR_Championships_Outdoor_2024.pdf": (OUT, False),
}
with transaction.atomic():
    for src, (name, indoor) in FIX.items():
        qs = ProtocolResult.objects.filter(source=src)
        print("ФАЙЛ\t%s\tстрок %d\tбыло: %s" % (src, qs.count(), set(qs.values_list("competition", flat=True))))
        qs.update(competition=name)
        for c in ArchiveCompetition.objects.filter(sources__contains=src):
            print("  справочник #%d\t%s\t%s\t%s" % (c.pk, c.start_date, c.name, "зал" if c.indoor else "стадион"))
            c.name, c.indoor = name, indoor
            c.save(update_fields=["name", "indoor"])
    walk = ArchiveCompetition.objects.filter(name__startswith="Чемпионат Республики Беларусь Республиканские соревнования")
    for c in walk:
        print("ходьба #%d %s -> по спортивной ходьбе" % (c.pk, c.start_date))
        ProtocolResult.objects.filter(archive_competition=c).update(competition="Чемпионат Республики Беларусь по спортивной ходьбе")
        c.name = "Чемпионат Республики Беларусь по спортивной ходьбе"
        c.save(update_fields=["name"])
    print("--- 2010 крупные старты ---")
    for c in ArchiveCompetition.objects.filter(start_date__year=2010, results__gte=100).order_by("start_date"):
        print("2010\t%s\t%s\t%d" % (c.start_date, c.name, c.results))
    for c in ArchiveCompetition.objects.filter(name__in=[IN, OUT]).order_by("start_date"):
        print("ЧРБ\t%s\t%s\t%d" % (c.start_date, "зал" if c.indoor else "стадион", c.results))
    if DRY:
        transaction.set_rollback(True)
        print("DRY: ничего не записано")
    else:
        print("ЗАПИСАНО")
