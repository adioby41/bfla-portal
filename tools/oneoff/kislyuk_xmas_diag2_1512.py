"""Только чтение: что загружено из Рождественских 2025 (по видам) и есть ли вид 1000 м шорт-трек."""
DRY = True
from django.db.models import Count
from apps.athletes.models import ProtocolResult, ArchiveCompetition
from apps.competitions.models import Discipline
SRC = "2025__декабрь__Рождественские старты_2025.pdf"
qs = ProtocolResult.objects.filter(source=SRC)
for row in qs.values("discipline__code", "athlete__sex", "date", "event_label").annotate(n=Count("id")).order_by("discipline__code"):
    print("BYDISC", row)
print("DISC", list(Discipline.objects.filter(code__startswith="run-1000").values_list("pk", "code", "name")))
ac = ArchiveCompetition.objects.filter(pk=171).values().first(); print("AC", ac)
for r in qs.filter(discipline__code__in=["run-1000-sh", "run-1000"]).select_related("athlete"):
    print("R1000", r.athlete.last_name, r.athlete.first_name, r.athlete.birth_date, r.result, r.place)
# женщины 1000 из PDF: есть ли их карточки и другие их строки в декабре 2025
import datetime as dt
from apps.athletes.models import Athlete
for ln, fn in [("Кислюк","Дарья"),("Суходольская","Анна"),("Германюк","Лия"),("Кривецкая","Софья"),("Степанушко","Надежда"),("Криворот","Милана"),("Бык","Андрей"),("Старостенко","Вадим")]:
    for a in Athlete.objects.filter(last_name=ln, first_name=fn):
        print("WHO", ln, fn, a.pk, a.birth_date, list(ProtocolResult.objects.filter(athlete=a, date__range=(dt.date(2025,12,10), dt.date(2025,12,31))).values_list("discipline__code","result","source")))
