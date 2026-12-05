# Только чтение: что видно в профиле Анисковец (45757) и Бушуновой про ОДМ/молот; откуда два набора диска 10.06.
import re
from collections import Counter
from datetime import date

from django.test import Client
from django.test.utils import override_settings

from apps.athletes.models import Athlete, ProtocolResult

DRY = True

def show(pk):
    with override_settings(ALLOWED_HOSTS=["*"]):
        html = Client().get(f"/athletes/{pk}/", HTTP_HOST="portal.bfla.eu").content.decode()
    text = re.sub(r"<script.*?</script>|<style.*?</style>", " ", html, flags=re.S)
    text = re.sub(r"<[^>]+>", "\n", text)
    lines = [l.strip() for l in text.split("\n") if l.strip()]
    print("PAGE", pk, len(lines))
    for i, l in enumerate(lines):
        if re.search(r"молот|Олимпийск|ОДМ", l, re.I):
            print("  L", i, " | ".join(lines[max(0, i - 3):i + 5])[:400])

show(45757)
for a in Athlete.objects.filter(last_name="Бушунова", first_name="Дарья"):
    print("BUSH", a.pk, a.birth_date)
    for x in ProtocolResult.objects.filter(athlete=a, discipline__code__startswith="hammer").order_by("date"):
        print("   ", x.pk, x.date, x.result, x.place, x.competition[:60], "|", x.source, x.archive_competition_id, repr(x.implement))
    show(a.pk)

rows = ProtocolResult.objects.filter(date__range=(date(2026, 6, 10), date(2026, 6, 11)), competition__icontains="Олимпийские")
print(Counter(rows.values_list("date", "source", "archive_competition_id", "competition")))
for r in rows.filter(discipline__code="discus").select_related("athlete").order_by("source", "event_label", "place"):
    print("D", r.pk, r.date, r.source, r.archive_competition_id, r.athlete.sex, r.place, r.result, r.athlete, repr(r.event_label))
