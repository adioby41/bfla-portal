"""Только чтение: чемпионаты/первенства — зал или стадион по месяцу, виду 60 м и отметке indoor."""
DRY = True
from collections import Counter

from apps.athletes.models import ArchiveCompetition, ProtocolResult

for c in ArchiveCompetition.objects.filter(name__iregex=r"чемпионат|первенство").order_by("start_date"):
    codes = Counter(ProtocolResult.objects.filter(archive_competition=c).values_list("discipline__code", flat=True))
    n60 = sum(v for k, v in codes.items() if k in ("run-60", "hurdles-60"))
    nsh = sum(v for k, v in codes.items() if k.endswith("-sh"))
    n100 = sum(v for k, v in codes.items() if k in ("run-100", "hurdles-100", "hurdles-110"))
    m = c.start_date.month
    winter = m in (11, 12, 1, 2, 3)
    signs = []
    if c.indoor and not winter: signs.append("зал не зимой")
    if not c.indoor and winter and (n60 or nsh): signs.append("зимой с 60м, но стадион")
    if c.indoor and n100: signs.append("зал, но есть 100м/с/б")
    if not c.indoor and n60 and not n100: signs.append("стадион, но 60м без 100м")
    if c.indoor != ("помещени" in c.name.lower()) and c.name.startswith("Чемпионат Республики Беларусь"): signs.append("имя ≠ отметке")
    if signs or c.name.startswith("Чемпионат Республики Беларусь"):
        print("C\t%d\t%s\t%s\t%s\t60м=%d\tsh=%d\t100м=%d\t%d\t%s" % (c.pk, c.start_date, "зал" if c.indoor else "стадион",
              "; ".join(signs) or "ok", n60, nsh, n100, c.results, c.name[:90]))
print("DRY: только чтение")
