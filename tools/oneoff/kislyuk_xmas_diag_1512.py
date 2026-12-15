"""Только чтение: почему у Кислюк Дарьи (06.04.2006) нет «Рождественских стартов» 17-18.12.2025."""
DRY = True
import datetime as dt
from django.db.models import Count
from apps.athletes.models import Athlete, ProtocolResult

print("== Карточки Кислюк ==")
for a in Athlete.objects.filter(last_name__icontains="кислюк").order_by("birth_date"):
    n = ProtocolResult.objects.filter(athlete=a).count()
    print("ATH", a.pk, a.last_name, a.first_name, a.middle_name, a.birth_date, a.sex, a.region_id,
          getattr(a, "status", ""), "protres", n)
    for r in ProtocolResult.objects.filter(athlete=a).select_related("discipline").order_by("-date")[:40]:
        print("   ", r.date, r.discipline.code, r.result, r.round, r.place, "|", r.competition, "|", r.source, "| ac", r.archive_competition_id)
for a in Athlete.objects.filter(first_name__icontains="дарья", birth_date=dt.date(2006, 4, 6)):
    print("SAME_BD", a.pk, a.last_name, a.first_name)

print("== Рождественские 2025 в архиве ==")
qs = ProtocolResult.objects.filter(date__range=(dt.date(2025, 12, 1), dt.date(2026, 1, 15)),
                                   competition__icontains="рождеств")
for row in qs.values("competition", "source", "date", "archive_competition_id").annotate(n=Count("id")).order_by("date"):
    print("XMAS", row)
print("XMAS 1000 Ж")
for r in qs.filter(discipline__code__startswith="run-1000").select_related("athlete", "discipline").order_by("discipline__code", "value"):
    print("   ", r.discipline.code, r.athlete.sex, r.athlete_id, r.athlete.last_name, r.athlete.first_name, r.athlete.birth_date, r.result, r.round, r.place)
print("SOURCES all xmas ever")
for row in ProtocolResult.objects.filter(competition__icontains="рождеств").values("source").annotate(n=Count("id")).order_by("source"):
    print("  ", row)
