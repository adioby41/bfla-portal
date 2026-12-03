# Только чтение: коды видов и пример записей прошлогодних Кулаковского и Беленького.
from django.db.models import Count
from apps.athletes.models import ProtocolResult
from apps.competitions.models import Discipline

DRY = True

print("CODES", " ".join(Discipline.objects.order_by("code").values_list("code", flat=True)))
srcs = ["2025__ноябрь__кулаковского_ходьба.pdf", "2025__ноябрь__кулаковского_юниоры, юниорки.pdf",
        "2025__ноябрь__кулаковского_юноши, девушки.pdf", "2025__ноябрь__Беленького 09-10.pdf", "2025__ноябрь__Беленького 11-12.pdf"]
for row in (ProtocolResult.objects.filter(source__in=srcs).values("source", "discipline__code", "event_label", "round", "implement")
            .annotate(n=Count("id")).order_by("source", "discipline__code")):
    print("EV", row)
for r in ProtocolResult.objects.filter(source__in=srcs).order_by("?")[:25]:
    print("ROW", r.athlete_id, r.discipline.code, r.result, r.value, r.date, r.round, r.place, r.implement, "|", r.event_label)
